"""Records the screen as a video.

The channel is copied from the stream server of enigma2, so picture and sound keep their quality. The menus are captured
as pictures in the meantime, a receiver manages one or two per second. ffmpeg joins both after the recording.
"""
from os import listdir, makedirs, rename, statvfs
from os.path import exists, getsize, join
from shlex import quote
from shutil import rmtree
from time import monotonic, time_ns
from enigma import eConsoleAppContainer, eTimer, iServiceInformation

from Components.Label import Label
from Screens.Screen import Screen

from . import _
from .pip import FFMPEG, streamUrl
from .settings import settings, writableFolder
from .tools import isComplete, runInThread, scaledSkin, uniquePath

GRAB = "/usr/bin/grab"
RECORD_ALL = "all"
RECORD_TV = "tv"
RECORD_OSD = "osd"
WORK_FOLDER = ".shootyourscreen_video"
VIDEO_SIZE = (1280, 720)
MIN_FREE_START = 300 * 1024 * 1024
MIN_FREE_STOP = 150 * 1024 * 1024
FRAME_INTERVAL = 0.5  # Seconds
FRAME_PAUSE = 150  # ms, enigma2 can't draw while it hands over the picture of the menus.
FRAME_TIMEOUT = 10  # Seconds
STREAM_TIMEOUT = 15  # Seconds until the first data.
MAX_HEIGHT = 1088  # The processor is too slow to join UHD with the menus.
INDICATOR = (18, 8, 114, 28)  # Left, top, width and height in the video.


class RecordIndicator(Screen):
	"""Shows the running time. The screen is only shown, so all keys keep working. It is cut out of the video."""

	skin = """
	<screen name="ScreenRecordIndicator" position="20,10" size="110,24" flags="wfNoBorder" backgroundColor="#ff000000" zPosition="100">
		<widget name="text" position="0,0" size="110,24" font="Regular;20" foregroundColor="#00ff4040" backgroundColor="#ff000000" borderColor="#00000000" borderWidth="2" transparent="1" valign="center" noWrap="1" />
	</screen>"""

	def __init__(self, session):
		self.skin = scaledSkin(self.skin)
		Screen.__init__(self, session)
		self["text"] = Label("REC 0:00")

	def setTime(self, seconds):
		self["text"].setText(f"REC {seconds // 60}:{seconds % 60:02d}")


def frameList(frames, length):
	"""Return the playlist for ffmpeg. frames are pairs of the time in seconds and the file name, sorted by time."""
	lines = ["ffconcat version 1.0"]
	times = [0.0] + [max(0.0, time) for time, name in frames[1:]]  # The first picture is also shown before its time.
	for index, (time, name) in enumerate(frames):
		end = times[index + 1] if index + 1 < len(frames) else max(length, times[index] + 0.1)
		lines += [f"file {name}", f"duration {max(0.04, end - times[index]):.3f}"]
	lines.append(f"file {frames[-1][1]}")  # ffmpeg ignores the duration of the last entry.
	return "\n".join(lines) + "\n"


def joinCommand(stream, playlist, target, length, interlaced=False, height=0, halfRate=False, copyAudio=True):
	width, videoHeight = VIDEO_SIZE
	left, top, boxWidth, boxHeight = INDICATOR
	menus = f"format=rgba,scale={width}:{videoHeight},drawbox=x={left}:y={top}:w={boxWidth}:h={boxHeight}:color=black@0:t=fill:replace=1"
	command = ["nice", "-n", "19", FFMPEG, "-nostdin", "-v", "error", "-y"]
	if stream:
		command += ["-fflags", "+genpts+discardcorrupt", "-i", quote(stream)]
	else:
		command += ["-f", "lavfi", "-i", quote(f"color=black:s={width}x{videoHeight}:r=10")]
	command += ["-f", "concat", "-safe", "0", "-i", quote(playlist)]
	if not interlaced:
		deinterlace = "framestep=2," if halfRate else ""  # 25 or 30 pictures per second are enough and need half the time.
	elif height > 576:
		deinterlace = "field=top,"  # Much faster than yadif and enough for the smaller video.
	else:
		deinterlace = "yadif,"
	filters = f"[0:v:0]{deinterlace}scale={width}:{videoHeight},setsar=1[tv];[1:v]{menus}[menus];[tv][menus]overlay=eof_action=repeat,format=yuv420p[out]"
	command += ["-filter_complex", quote(filters), "-map", quote("[out]")]
	if stream:
		command += ["-map", quote("0:a?"), "-c:a", "copy" if copyAudio else "aac"]
	else:
		command += ["-t", f"{length:.3f}"]
	command += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "21", quote(target)]
	return " ".join(command)


class ScreenRecorder:
	def __init__(self):
		self.session = None
		self.showMessage = None
		self.fileName = None
		self.active = False
		self.joining = False
		self.job = None
		self.indicator = None
		self.streamContainer = None
		self.frameContainer = None
		self.joinContainer = None
		self.startTimer = eTimer()
		self.startTimer.callback.append(self.begin)
		self.secondTimer = eTimer()
		self.secondTimer.callback.append(self.secondPassed)
		self.frameTimer = eTimer()
		self.frameTimer.callback.append(self.grabFrame)
		self.frameWatchdog = eTimer()
		self.frameWatchdog.callback.append(self.frameTimedOut)

	def start(self, session, showMessage, fileName):
		self.session = session
		self.showMessage = showMessage
		self.fileName = fileName

	def toggle(self, mode=None, delay=0):
		if self.active:
			self.stop()
			return
		if self.joining:
			self.showMessage(_("The last video is still being created."), error=True)
			return
		self.active = True
		self.job = {"mode": mode or settings.recordmode.value}
		self.startTimer.start(max(1, delay), True)

	def currentReference(self):
		reference = self.session.nav.getCurrentlyPlayingServiceReference()
		return reference.toString() if reference else ""

	def begin(self):
		job = self.job
		mode = job["mode"]
		job["reference"] = self.currentReference()
		url = streamUrl(job["reference"])
		if mode != RECORD_OSD and not url:
			self.failed(_("Only TV channels can be recorded, but no streams and recordings. The menus can always be recorded."))
			return
		if mode != RECORD_TV and not exists(FFMPEG):
			self.failed(_("Videos with menus need ffmpeg."))
			return
		service = self.session.nav.getCurrentService()
		info = service and service.info()
		job["height"] = info.getInfo(iServiceInformation.sVideoHeight) if info else -1
		job["interlaced"] = bool(info) and info.getInfo(iServiceInformation.sProgressive) == 0
		job["halfRate"] = bool(info) and info.getInfo(iServiceInformation.sFrameRate) > 30000
		if mode == RECORD_ALL and job["height"] > MAX_HEIGHT:
			self.failed(_("The receiver is too slow for UHD with menus. Record the video or the menus only."))
			return
		try:
			folder, replaced = writableFolder()
			if replaced or self.freeBytes(folder) < MIN_FREE_START:
				self.failed(_("The selected drive is missing, full or write protected."))
				return
			for name in listdir(folder):
				if name.startswith(WORK_FOLDER):  # Left behind when enigma2 was restarted during a recording.
					rmtree(join(folder, name), ignore_errors=True)
			job["folder"], job["work"] = folder, join(folder, f"{WORK_FOLDER}_{time_ns()}")
			makedirs(job["work"])
		except OSError as err:
			print(f"[ShootYourScreen] No folder for the video: {err}")
			self.failed(_("The selected drive is missing, full or write protected."))
			return
		job["name"] = self.fileName("video")
		job["stream"] = join(job["work"], "stream.ts") if mode != RECORD_OSD else None
		job["frames"] = []
		job["requested"] = monotonic()
		job["started"] = None if job["stream"] else job["requested"]
		self.indicator = self.session.instantiateDialog(RecordIndicator)
		self.indicator.show()
		if job["stream"]:
			self.streamContainer = self.run(f"wget -q -O {quote(job['stream'])} {quote(url)}", self.streamFinished)
			if not self.streamContainer:
				self.failed(_("The channel can't be recorded."))
				return
		self.secondTimer.start(250)
		if mode != RECORD_TV:
			self.grabFrame()

	def run(self, command, callback):
		print(f"[ShootYourScreen] {command}")
		container = eConsoleAppContainer()
		container.appClosed.append(callback)
		return None if container.execute(command) else container

	def kill(self, container):
		if container:
			del container.appClosed[:]
			container.kill()

	def freeBytes(self, folder):
		status = statvfs(folder)
		return status.f_bavail * status.f_frsize

	def secondPassed(self):
		job = self.job
		now = monotonic()
		if job["started"] is None:
			if exists(job["stream"]) and getsize(job["stream"]):
				job["started"] = now
			elif now - job["requested"] > STREAM_TIMEOUT:
				self.failed(_("The channel can't be recorded."))
			return
		seconds = int(now - job["started"])
		if seconds == job.get("seconds"):
			return
		job["seconds"] = seconds
		self.indicator.setTime(seconds)
		if seconds >= int(settings.recordlength.value) * 60:
			self.stop()
		elif job["stream"] and self.currentReference() != job["reference"]:
			self.stop(_("The channel was changed."))
		elif seconds % 5 == 0:
			try:
				needed = getsize(job["stream"]) if job["mode"] == RECORD_ALL else 0  # The joined video needs its own space.
				full = self.freeBytes(job["folder"]) < MIN_FREE_STOP + needed
			except OSError:
				full = True
			if full:
				self.stop(_("The selected drive is missing, full or write protected."))

	def streamFinished(self, retVal):
		self.streamContainer = None
		if self.job["started"] is None:
			self.failed(_("The channel can't be recorded."))
		else:
			self.stop(_("The stream of the channel has ended."))

	def grabFrame(self):
		job = self.job
		name = f"{len(job['frames']) + job.get('missing', 0):06d}.png"
		job["frame"] = (monotonic(), name)
		self.frameWatchdog.start(FRAME_TIMEOUT * 1000, True)
		self.frameContainer = self.run(f"{GRAB} -q -o -r {VIDEO_SIZE[0]} -p {quote(join(job['work'], name))}", self.frameFinished)
		if not self.frameContainer:
			self.frameFinished(-1)

	def frameTimedOut(self):
		self.kill(self.frameContainer)
		self.frameFinished(-1)

	def frameFinished(self, retVal):
		self.frameContainer = None
		self.frameWatchdog.stop()
		job = self.job
		time, name = job["frame"]
		if retVal == 0 and isComplete(join(job["work"], name)):
			job["frames"].append((time, name))
		else:  # The previous picture stays visible, for example while the teletext is open.
			job["missing"] = job.get("missing", 0) + 1
		self.frameTimer.start(max(FRAME_PAUSE, round((time + FRAME_INTERVAL - monotonic()) * 1000)), True)

	def halt(self):
		for timer in (self.startTimer, self.secondTimer, self.frameTimer, self.frameWatchdog):
			timer.stop()
		self.kill(self.streamContainer)
		self.kill(self.frameContainer)
		self.streamContainer = self.frameContainer = None
		if self.indicator:
			indicator, self.indicator = self.indicator, None
			self.session.deleteDialog(indicator)
		self.active = False

	def stop(self, reason=None):
		job = self.job
		started = job.get("started")
		self.halt()
		if started is None:  # Stopped before anything was recorded.
			self.finish()
			return
		job["length"] = monotonic() - started
		if job["mode"] == RECORD_TV:
			self.keepStream(reason)
			return
		if not job["frames"]:
			if job["stream"]:
				self.keepStream(_("The menus could not be added to the video."))
			else:
				self.failed(_("The video could not be created."))
			return
		job["playlist"] = join(job["work"], "menus.txt")
		job["target"] = join(job["work"], "video.mkv")
		try:
			with open(job["playlist"], "w") as file:
				file.write(frameList([(time - started, name) for time, name in job["frames"]], job["length"]))
		except OSError as err:
			print(f"[ShootYourScreen] No playlist: {err}")
			self.joinFinished(-1)
			return
		self.joining = True
		text = _("The recording has ended. The video is now being created, this takes longer than the recording.")
		self.showMessage(f"{reason}\n{text}" if reason else text)
		self.join(True)

	def join(self, copyAudio):
		job = self.job
		job["copyAudio"] = copyAudio
		self.joinContainer = self.run(joinCommand(job["stream"], job["playlist"], job["target"], job["length"], job["interlaced"], job["height"], job["halfRate"], copyAudio), self.joinFinished)
		if not self.joinContainer:
			self.joinFinished(-1)

	def joinFinished(self, retVal):
		self.joinContainer = None
		job = self.job
		if retVal == 0 and exists(job["target"]) and getsize(job["target"]):
			self.save(job["target"], ".mkv")
		elif job["stream"] and job.get("copyAudio"):  # Some kinds of sound don't fit into the file.
			self.join(False)
		elif job["stream"]:
			self.keepStream(_("The menus could not be added to the video."))
		else:
			self.failed(_("The video could not be created."))

	def keepStream(self, reason=None):
		self.save(self.job["stream"], ".ts", reason)

	def save(self, source, extension, reason=None):
		path = uniquePath(self.job["folder"], self.job["name"], extension)
		try:
			rename(source, path)
		except OSError as err:
			print(f"[ShootYourScreen] The video can't be saved: {err}")
			self.failed(_("The video could not be created."))
			return
		print(f"[ShootYourScreen] Saved '{path}'.")
		self.finish()
		text = _("Video successfully saved as:\n%s") % f"{path} ({max(1, getsize(path) // 1048576)} MB)"
		self.showMessage(f"{reason}\n{text}" if reason else text)

	def failed(self, text):
		self.halt()
		self.finish()
		self.showMessage(text, error=True)

	def finish(self):
		job, self.job = self.job, None
		self.active = self.joining = False
		work = job.get("work")
		if work:
			runInThread(lambda: rmtree(work, ignore_errors=True), lambda result, error: None)


screenRecorder = ScreenRecorder()
