from datetime import datetime
from os.path import basename, dirname, exists
from shlex import quote
from shutil import copyfile
from time import monotonic
from enigma import eActionMap, eConsoleAppContainer, eTimer, getDesktop

from Screens.MessageBox import MessageBox
from ServiceReference import ServiceReference
from Tools.Notifications import AddNotification

from . import _
from .pip import pipArea, pipCommand
from .settings import LONG_ONLY_BUTTONS, settings, writableFolder
from .tools import cleanName, isComplete, pillowText, removeFile, removeOldest, runInThread, screenLocked, sizeText, uniquePath
from .video import screenRecorder

GRAB = "/usr/bin/grab"
LCD_DUMP = "/tmp/lcd.png"  # Written by enigma2.
EXTENSIONS = {"": ".bmp", "-j": ".jpg", "-p": ".png"}
MODE_ALL = "all"
MODE_VIDEO = "-v"
MODE_OSD = "-o"
MODE_LCD = "lcd"
MODE_PIP = "pip"
MODE_RECORD = "record"
FLAG_MAKE = 0
FLAG_BREAK = 1
FLAG_REPEAT = 2
FLAG_LONG = 3
MAX_WIDTH = 1920  # Only some UHD receivers can grab more.
TIMEOUT = 60  # Seconds, grab can hang when the video decoder has a problem.
PIP_TIMEOUT = 12  # Seconds, the screenshot is saved without the small picture then.
HIDE_DELAY = 200  # ms, the picture of the last screenshot must be gone.
MENU_CLOSE_DELAY = 800  # ms, the menu must be gone before the screenshot is taken.
WAIT_BUTTONS = (114, 115, 138, 388)  # Volume, help and text: no screen needs them to get to the place for the screenshot.
WAIT_TIMEOUT = 180  # Seconds
WAIT_MESSAGE = 6  # Seconds
PARTS = {  # Lossless files for a screenshot with picture in picture.
	MODE_ALL: "/tmp/shootyourscreen_all.bmp",
	MODE_OSD: "/tmp/shootyourscreen_osd.png",  # Only png keeps the transparency for Pillow.
	MODE_PIP: "/tmp/shootyourscreen_pip.png"  # The ffmpeg of the images has no encoder for bmp.
}


def grabCommand(mode, path, width=None, pictureFormat=None):
	part = pictureFormat is not None
	if not part:
		pictureFormat = settings.pictureformat.value
	command = [GRAB, "-q"]
	if mode in (MODE_VIDEO, MODE_OSD):
		command.append(mode)
	if width:
		command.append(f"-r {width}")
	if settings.keepaspect.value:
		command.append("-n")
	if settings.letterbox.value and not part:
		command.append("-l")
	if settings.bicubic.value:
		command.append("-b")
	if pictureFormat == "-j":
		command.append(f"-j {settings.jpegquality.value}")
	elif pictureFormat == "-p":
		command.append("-p")
	command.append(quote(path))
	return " ".join(command)


class ScreenshotCapture:
	def __init__(self):
		self.session = None
		self.busy = False
		self.pressedLong = None
		self.waitingSince = None
		self.swallowed = None
		self.learner = None  # Gets all keys while the user selects an own button.
		self.job = None
		self.container = None
		self.feedback = None
		self.timer = eTimer()
		self.timer.callback.append(self.grab)
		self.lcdTimer = eTimer()
		self.lcdTimer.callback.append(self.lcdDumped)
		self.pipTimer = eTimer()
		self.pipTimer.callback.append(self.pipTimedOut)
		self.waitTimer = eTimer()
		self.waitTimer.callback.append(self.stopWaiting)
		self.watchdog = eTimer()
		self.watchdog.callback.append(self.timedOut)

	def start(self, session):
		self.session = session
		screenRecorder.start(session, self.showMessage, self.fileName)
		eActionMap.getInstance().bindAction("", -0x7FFFFFFF, self.keyPressed)

	def buttonMode(self, key):
		key = str(key)
		for button, mode in (
			(settings.buttonchoice, settings.picturetype.value),
			(settings.buttonvideo, MODE_VIDEO),
			(settings.buttonosd, MODE_OSD),
			(settings.buttonlcd, MODE_LCD),
			(settings.buttonpip, MODE_PIP),
			(settings.buttonrecord, MODE_RECORD)
		):
			if button.value == key:
				return mode
		return None

	def waitForButton(self):
		"""Take the screenshot with the next press of one of the WAIT_BUTTONS, all other keys keep working."""
		self.waitingSince = monotonic()
		self.waitTimer.start(WAIT_TIMEOUT * 1000, True)
		self.showMessage(_("Open what you want to capture, then press TEXT, HELP or a volume button."), timeout=WAIT_MESSAGE)

	def stopWaiting(self):
		self.waitTimer.stop()
		self.waitingSince = None

	def waitedKey(self, key, flag):
		if flag == FLAG_MAKE:
			self.swallowed = None
			if self.waitingSince is not None and key in WAIT_BUTTONS:
				self.swallowed = key
				remaining = self.waitingSince + WAIT_MESSAGE + 0.5 - monotonic()  # The message must not be in the picture.
				self.capture(minDelay=max(0, round(remaining * 1000)))
				return True
			return False
		if self.swallowed != key:
			return False
		if flag == FLAG_BREAK:
			self.swallowed = None
		return True

	def keyPressed(self, key, flag):  # Return 1 to keep the key away from enigma2.
		if self.learner:
			self.learner(key, flag)
			return 1
		if self.waitedKey(key, flag):
			return 1
		if not settings.enable.value:
			return 0
		mode = self.buttonMode(key)
		if mode is None:
			return 0
		wasLong = self.pressedLong == key
		if flag == FLAG_BREAK:
			self.pressedLong = None
		if settings.switchhelp.value and str(key) not in LONG_ONLY_BUTTONS:  # Short press, the long press stays with enigma2.
			if flag == FLAG_MAKE:
				self.pressedLong = None
				return 1
			if flag == FLAG_LONG:
				self.pressedLong = key
			elif flag == FLAG_BREAK and not wasLong:
				self.capture(mode)
				return 1
			return 0
		if flag == FLAG_LONG:
			self.pressedLong = key
			self.capture(mode)
			return 1
		return 1 if wasLong and flag in (FLAG_BREAK, FLAG_REPEAT) else 0

	def capture(self, mode=None, minDelay=0):
		self.stopWaiting()
		if screenRecorder.active or mode == MODE_RECORD:  # Every button for screenshots ends the recording.
			screenRecorder.toggle(delay=minDelay)
			return True
		if self.busy:
			print("[ShootYourScreen] The last screenshot is still in progress.")
			return False
		self.busy = True
		self.job = {"mode": mode or settings.picturetype.value}
		self.watchdog.start((settings.delay.value + TIMEOUT) * 1000, True)
		if self.feedback:
			self.feedback.wipe()
			minDelay = max(minDelay, HIDE_DELAY)
		delay = max(settings.delay.value * 1000, minDelay)
		if delay:
			self.timer.start(delay, True)
		else:
			self.grab()
		return True

	def grab(self):
		job = self.job
		mode = job["mode"]
		if mode == MODE_PIP:
			if not getattr(self.session, "pipshown", False):
				self.failed(_("Picture in picture is not active."))
				return
			if not pipCommand(self.session, PARTS[MODE_PIP]):
				self.failed(_("The small picture can't be captured. This needs ffmpeg and a channel in the small picture."))
				return
		try:
			folder, job["replaced"] = writableFolder()
		except OSError as err:
			print(f"[ShootYourScreen] No writable folder: {err}")
			self.failed(_("Sorry, your device for screenshots is not writeable.\n\nPlease choose another one."))
			return
		job["window"] = self.windowArea() if mode == MODE_OSD and settings.cropwindow.value else None
		extension = ".png" if mode == MODE_LCD else EXTENSIONS[settings.pictureformat.value]
		job["path"] = uniquePath(folder, self.fileName(), extension)
		if mode == MODE_LCD:
			self.grabLCD()
			return
		job["pip"] = pipArea(self.session) if mode == MODE_ALL and pipCommand(self.session, PARTS[MODE_PIP]) else None
		job["steps"] = list(PARTS) if job["pip"] else [mode]
		job["parts"] = bool(job["pip"]) or mode == MODE_PIP
		size = settings.picturesize.value
		self.runGrab(int(size.split()[1]) if size != "default" else None)

	def runGrab(self, width):
		step = self.job["steps"][0]
		if step == MODE_PIP:
			command = pipCommand(self.session, PARTS[step]) or "false"  # It can be closed meanwhile.
			self.pipTimer.start(PIP_TIMEOUT * 1000, True)
		elif self.job["parts"]:
			command = grabCommand(step, PARTS[step], width, "-p" if step == MODE_OSD else "")
		else:
			command = grabCommand(step, self.job["path"], width)
		print(f"[ShootYourScreen] {command}")
		self.job["width"] = width
		self.container = eConsoleAppContainer()
		self.container.appClosed.append(self.grabFinished)
		if self.container.execute(command):
			self.grabFinished(-1)

	def killContainer(self):
		if self.container:
			del self.container.appClosed[:]
			self.container.kill()
			self.container = None

	def pipTimedOut(self):
		print("[ShootYourScreen] No small picture from the stream.")
		self.killContainer()
		self.grabFinished(-1)

	def timedOut(self):
		print("[ShootYourScreen] The screenshot took too long.")
		self.killContainer()
		self.timer.stop()
		self.lcdTimer.stop()
		if exists(self.job.get("path", "")):
			removeFile(self.job["path"])
		self.failed()

	def grabFinished(self, retVal):
		self.container = None
		self.pipTimer.stop()
		job = self.job
		step = job["steps"][0]
		path = PARTS[step] if job["parts"] else job["path"]
		complete = retVal == 0 and isComplete(path)
		if not complete and exists(path):
			removeFile(path)
		if complete or step != job["mode"]:  # The screenshot is still useful when a part is missing.
			del job["steps"][0]
			if not job["steps"] or job["steps"][0] == MODE_PIP:  # The screen is captured, the small picture comes from the stream.
				if not self.feedback:
					self.flash()
			if job["steps"]:
				self.runGrab(job["width"])
				return
			if job["parts"]:
				self.convert()
			else:
				self.cropWindow()
			return
		if (job["width"] or 0) > MAX_WIDTH:
			self.runGrab(MAX_WIDTH)
			return
		self.failed()

	def grabLCD(self):
		if exists(LCD_DUMP):
			removeFile(LCD_DUMP)
		try:
			from enigma import eDBoxLCD
			display = eDBoxLCD.getInstance()
			if hasattr(display, "dumpLCD"):
				display.dumpLCD(True)
			if not exists(LCD_DUMP) and hasattr(display, "setDump"):  # openHDF has no dumpLCD, in OpenViX it is empty.
				display.setDump(True)
				display.setDump(False)  # openHDF would write the file with every update of the display.
		except (AttributeError, ImportError) as err:
			print(f"[ShootYourScreen] No display dump: {err}")
			self.failed(_("The front display can't be captured."))
			return
		self.lcdTimer.start(500, True)  # Some images write the file with the next display update.

	def lcdDumped(self):
		try:
			copyfile(LCD_DUMP, self.job["path"])
		except OSError as err:
			print(f"[ShootYourScreen] No display dump: {err}")
			self.failed(_("The front display can't be captured."))
			return
		self.flash()
		self.saved()

	def windowArea(self):
		dialog = self.session.current_dialog
		if not (dialog and dialog.shown and dialog.instance):
			return None
		position, size, desktop = dialog.instance.position(), dialog.instance.size(), getDesktop(0).size()
		if size.width() < 1 or size.height() < 1 or (size.width() >= desktop.width() and size.height() >= desktop.height()):
			return None
		return position.x(), position.y(), size.width(), size.height(), desktop.width(), desktop.height()

	def cropWindow(self):
		if not self.job["window"]:
			self.saved()
			return
		job = self.job
		path, window = job["path"], job["window"]

		def work():
			from .imaging import cropToWindow
			cropToWindow(path, window, int(settings.jpegquality.value))

		def done(result, error):  # The uncropped picture stays when it fails.
			if job is self.job:
				self.saved()

		runInThread(work, done)

	def convert(self):
		job = self.job
		path, area = job["path"], job["pip"]
		quality, letterbox, width = int(settings.jpegquality.value), settings.letterbox.value, job["width"]

		def work():
			from .imaging import addPip, convertPicture
			if area:
				addPip(PARTS[MODE_ALL], PARTS[MODE_PIP], PARTS[MODE_OSD], area, path, quality, letterbox)
			else:
				convertPicture(PARTS[MODE_PIP], path, width, quality)

		def done(result, error):
			if job is not self.job:  # It took too long and the failure was already shown.
				if error is None and exists(path):
					removeFile(path)
			elif error is None and isComplete(path):
				self.saved()
			else:
				if exists(path):
					removeFile(path)
				self.failed(pillowText() if isinstance(error, ImportError) else None)

		runInThread(work, done)

	def flash(self):
		self.closeFeedback()
		if settings.animation.value and not screenLocked():
			from .feedback import ScreenshotFeedback  # Not needed at the start of enigma2.
			self.feedback = self.session.instantiateDialog(ScreenshotFeedback, self.feedbackFinished)
			self.feedback.flash()

	def feedbackFinished(self, path):
		self.closeFeedback()
		if path:  # The picture can't be shown.
			self.showMessage(self.savedText(path))

	def closeFeedback(self):
		if self.feedback:
			feedback, self.feedback = self.feedback, None
			self.session.deleteDialog(feedback)

	def fileName(self, prefix=None):
		info = ""
		try:
			if settings.nameinfo.value == "window":
				dialog = self.session.current_dialog
				info = dialog.getTitle() if dialog and dialog.shown else ""
			elif settings.nameinfo.value != "none":
				info = self.serviceInfo(settings.nameinfo.value == "event")
		except Exception as err:  # A missing name must not prevent the screenshot.
			print(f"[ShootYourScreen] No name for the file: {err!r}")
		parts = [cleanName(prefix or settings.prefix.value, 40), cleanName(info), datetime.now().strftime("%Y-%m-%d_%H-%M-%S")]
		return "_".join(part for part in parts if part)

	def serviceInfo(self, event):
		if event:
			service = self.session.nav.getCurrentService()
			info = service and service.info()
			current = info and info.getEvent(0)
			if current and current.getEventName():
				return current.getEventName()
		reference = self.session.nav.getCurrentlyPlayingServiceReference()
		return ServiceReference(reference).getServiceName() if reference else ""

	def finish(self):
		self.watchdog.stop()
		job, self.job, self.busy = self.job, None, False
		self.pipTimer.stop()
		if job.get("parts"):
			for path in PARTS.values():
				if exists(path):
					removeFile(path)
		return job

	def failed(self, text=None):
		self.finish()
		self.closeFeedback()
		self.showMessage(text or _("Grabbing Screenshot failed !!!"), error=True)

	def savedText(self, path):
		return _("Screenshot successfully saved as:\n%s") % f"{path} ({sizeText(path)})"

	def saved(self):
		job = self.finish()
		path = job["path"]
		print(f"[ShootYourScreen] Saved '{path}'.")
		limit, prefix = int(settings.maxfiles.value), cleanName(settings.prefix.value, 40)
		if limit:
			runInThread(lambda: removeOldest(dirname(path), prefix, limit, path), lambda result, error: None)
		text = self.savedText(path)
		if job["replaced"]:
			warning = _("The selected drive is missing, full or write protected.")
			self.showMessage(f"{warning}\n{text}", error=True)
		elif not settings.preview.value and not self.feedback:
			self.showMessage(text)
		if self.feedback:
			self.feedback.showResult(None if settings.preview.value else path, basename(path))
		if settings.preview.value:
			self.openPreview(path)

	def openPreview(self, path):
		from .gallery import ScreenshotViewer  # Not needed at the start of enigma2.
		if self.session.in_exec and not screenLocked():
			self.session.open(ScreenshotViewer, path)
		else:
			AddNotification(ScreenshotViewer, path)

	def showMessage(self, text, error=False, timeout=None):
		timeout = str(timeout or settings.timeout.value)
		if timeout == "off":
			if not error:
				return
			timeout = "5"
		show = getattr(self.session, "showError" if error else "showInfo", None)
		if show and timeout != "0" and not screenLocked():
			show(text, int(timeout))  # Visible above every screen.
		else:
			AddNotification(MessageBox, text, MessageBox.TYPE_ERROR if error else MessageBox.TYPE_INFO, timeout=int(timeout))


screenshotCapture = ScreenshotCapture()
