from os.path import basename, dirname, exists, splitext
from enigma import ePoint, eSize

from Components.ActionMap import HelpableActionMap, HelpableNumberActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from Components.Sources.StaticText import StaticText
from Screens.ChoiceBox import ChoiceBox
from Screens.HelpMenu import HelpableScreen
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Tools.LoadPixmap import LoadPixmap

from . import _
from .settings import settings
from .tools import pillowText, removeFile, runInThread, scaledSkin, uniquePath

CANVAS = "/tmp/.shootyourscreen_editor.jpg"
UNDO_STEPS = 5
UNDO_PIXELS = 12 * 1920 * 1080 // 2  # About 50 MB, so there are fewer steps for UHD pictures.
MIN_AREA = 8
QUALITIES = (100, 90, 80, 60, 40, 20, 10)
EDGES = ("top", "bottom", "left", "right")


class ScreenshotEditor(Screen, HelpableScreen):
	skin = """
	<screen name="ScreenshotEditor" position="0,0" size="1280,720" flags="wfNoBorder" backgroundColor="#00202020">
		<widget name="canvas" position="0,0" size="1280,630" />
		<widget name="top" position="0,0" size="1,1" backgroundColor="#00ffff00" zPosition="2" />
		<widget name="bottom" position="0,0" size="1,1" backgroundColor="#00ffff00" zPosition="2" />
		<widget name="left" position="0,0" size="1,1" backgroundColor="#00ffff00" zPosition="2" />
		<widget name="right" position="0,0" size="1,1" backgroundColor="#00ffff00" zPosition="2" />
		<widget source="info" render="Label" position="20,635" size="1240,30" font="Regular;18" valign="center" transparent="1" />
		<widget source="key_red" render="Label" position="20,675" size="230,35" backgroundColor="#009f1313" font="Regular;20" halign="center" valign="center" />
		<widget source="key_green" render="Label" position="260,675" size="230,35" backgroundColor="#001f771f" font="Regular;20" halign="center" valign="center" />
		<widget source="key_yellow" render="Label" position="500,675" size="230,35" backgroundColor="#00a08500" font="Regular;20" halign="center" valign="center" />
		<widget source="key_blue" render="Label" position="740,675" size="230,35" backgroundColor="#0018188b" font="Regular;20" halign="center" valign="center" />
		<widget source="key_ok" render="Label" position="980,675" size="280,35" font="Regular;20" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session, path):
		self.skin = scaledSkin(self.skin)
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.setTitle(_("Edit screenshot"))
		self.path = path
		self.picture = None
		self.quality = None  # The quality from the settings until another one is selected.
		self.fileSize = None
		self.history = []
		self.area = None
		self.view = None
		self.resizing = False
		self.busy = False
		self.closed = False
		self["canvas"] = Pixmap()
		for edge in EDGES:
			self[edge] = Label()
		self["info"] = StaticText(_("Please wait..."))
		self["key_red"] = StaticText(_("Cancel"))
		self["key_green"] = StaticText(_("Save a copy"))
		self["key_yellow"] = StaticText(_("Undo"))
		self["key_blue"] = StaticText(_("Change size"))
		self["key_ok"] = StaticText(_("OK: Functions"))
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions", "MenuActions", "DirectionActions"], {
			"ok": (self.functions, _("Select a function")),
			"menu": (self.functions, _("Select a function")),
			"cancel": (self.cancel, _("Close without saving")),
			"red": (self.cancel, _("Close without saving")),
			"green": (self.save, _("Save a copy")),
			"yellow": (self.undo, _("Undo the last change")),
			"blue": (self.toggleResizing, _("Move the frame or change its size")),
			"up": (lambda: self.moveFrame(0, -1), _("Move the frame or change its size")),
			"down": (lambda: self.moveFrame(0, 1), _("Move the frame or change its size")),
			"left": (lambda: self.moveFrame(-1, 0), _("Move the frame or change its size")),
			"right": (lambda: self.moveFrame(1, 0), _("Move the frame or change its size"))
		}, prio=0)
		coarse = _("Move the frame or change its size in large steps")
		self["numbers"] = HelpableNumberActionMap(self, ["NumberActions"], {
			"2": (lambda number: self.moveFrame(0, -10), coarse),
			"8": (lambda number: self.moveFrame(0, 10), coarse),
			"4": (lambda number: self.moveFrame(-10, 0), coarse),
			"6": (lambda number: self.moveFrame(10, 0), coarse),
			"0": (lambda number: self.wholePicture(), _("Set the frame to the whole picture"))
		}, prio=0)
		self.onLayoutFinish.append(self.layoutFinished)
		self.onClose.append(self.cleanup)

	def cleanup(self):
		self.closed = True
		self.picture = None
		self.history = []
		if exists(CANVAS):
			removeFile(CANVAS)

	def layoutFinished(self):
		size = self["canvas"].instance.size()
		self.canvasSize = size.width(), size.height()
		self.canvasPosition = self["canvas"].instance.position().x(), self["canvas"].instance.position().y()
		self.showFrame(False)
		self.change(self.load, self.quality, remember=False)

	def load(self, image):
		from .imaging import loadImage
		return loadImage(self.path)

	def apply(self, function, *args):
		"""Run function(image, *args) in the background and show the result."""
		self.change(lambda image: function(image, *args), self.quality)

	def change(self, function, quality, remember=True):
		if self.busy:
			return
		self.busy = True
		self["info"].setText(_("Please wait..."))
		before = self.picture, self.quality
		image = self.picture

		def work():
			from .imaging import renderResult
			result = function(image)
			return result, renderResult(result, self.canvasSize, CANVAS, quality)

		def done(result, error):
			if self.closed:
				if exists(CANVAS):
					removeFile(CANVAS)
				return
			self.busy = False
			if error:
				if self.picture is None:
					self.session.openWithCallback(lambda *args: self.close(None), MessageBox, pillowText() if isinstance(error, ImportError) else _("The picture can't be edited:\n%s") % error, MessageBox.TYPE_ERROR, timeout=30)
				else:
					self.session.open(MessageBox, _("The function failed:\n%s") % error, MessageBox.TYPE_ERROR, timeout=10)
					self.showInfo()
				return
			if remember:
				self.remember(before)
			sizeChanged = image is None or image.size != result[0].size
			self.picture, (self.view, self.fileSize) = result
			self.quality = quality
			self["canvas"].instance.setPixmap(LoadPixmap(CANVAS, cached=False))
			if sizeChanged:
				self.area = (0, 0) + self.picture.size
			self.showFrame()

		runInThread(work, done)

	def remember(self, state):
		self.history = (self.history + [state])[-UNDO_STEPS:]
		while len(self.history) > 1 and sum(image.width * image.height for image, quality in self.history) > UNDO_PIXELS:
			self.history.pop(0)

	def undo(self):
		if self.history and not self.busy:
			previous, quality = self.history.pop()
			self.change(lambda image: previous, quality, remember=False)

	def wholePicture(self):
		if self.picture and not self.busy:
			self.area = (0, 0) + self.picture.size
			self.showFrame()

	def isWholePicture(self):
		return self.area == (0, 0) + self.picture.size

	def toggleResizing(self):
		self.resizing = not self.resizing
		self["key_blue"].setText(_("Move frame") if self.resizing else _("Change size"))
		if self.picture and not self.busy:
			self.showInfo()

	def moveFrame(self, stepX, stepY):
		if self.busy or not self.picture:
			return
		width, height = self.picture.size
		if self.isWholePicture():  # A frame around everything can't be moved, start with a smaller one.
			self.area = width // 4, height // 4, width * 3 // 4, height * 3 // 4
			self.showFrame()
			return
		left, top, right, bottom = self.area
		unit = max(1, round(4 * width / self.view[2]))
		stepX, stepY = stepX * unit, stepY * unit
		if self.resizing:
			right = max(min(left + MIN_AREA, width), min(right + stepX, width))
			bottom = max(min(top + MIN_AREA, height), min(bottom + stepY, height))
		else:
			stepX = max(-left, min(stepX, width - right))
			stepY = max(-top, min(stepY, height - bottom))
			left, right, top, bottom = left + stepX, right + stepX, top + stepY, bottom + stepY
		self.area = left, top, right, bottom
		self.showFrame()

	def showFrame(self, visible=True):
		if not visible:
			for edge in EDGES:
				self[edge].hide()
			return
		viewLeft, viewTop, viewWidth, viewHeight = self.view
		scaleX, scaleY = viewWidth / self.picture.width, viewHeight / self.picture.height
		left = self.canvasPosition[0] + viewLeft + round(self.area[0] * scaleX)
		top = self.canvasPosition[1] + viewTop + round(self.area[1] * scaleY)
		width = max(4, round((self.area[2] - self.area[0]) * scaleX))
		height = max(4, round((self.area[3] - self.area[1]) * scaleY))
		line = max(2, self.canvasSize[0] // 480)
		for edge, x, y, w, h in (
			("top", left, top, width, line),
			("bottom", left, top + height - line, width, line),
			("left", left, top, line, height),
			("right", left + width - line, top, line, height)
		):
			self[edge].instance.move(ePoint(x, y))
			self[edge].instance.resize(eSize(w, h))
			self[edge].show()
		self.showInfo()

	def showInfo(self):
		left, top, right, bottom = self.area
		mode = _("Arrow keys and 2/4/6/8 change the size of the frame") if self.resizing else _("Arrow keys and 2/4/6/8 move the frame")
		quality = f", jpg {self.quality} %, {max(1, self.fileSize // 1024)} KB" if self.quality else ""
		self["info"].setText(f"{basename(self.path)}  {self.picture.width}x{self.picture.height}{quality}  |  {right - left}x{bottom - top} @ {left},{top}  |  {mode}")

	def choose(self, title, choices):
		self.session.openWithCallback(lambda choice: choice and choice[1](), ChoiceBox, title=title, list=choices)

	def functions(self):
		if self.busy or not self.picture:
			return
		from . import imaging
		area = self.area

		def run(function, *args):
			return lambda: self.apply(function, *args)

		choices = []
		if not self.isWholePicture():
			choices.append((_("Crop to the frame"), run(imaging.crop, area)))
		choices += [
			(_("Pixelate the frame"), run(imaging.pixelate, area)),
			(_("Blacken the frame"), run(imaging.blacken, area)),
			(_("Draw a red border"), run(imaging.frame, area)),
			(_("Draw an arrow"), self.chooseArrow),
			(_("Write a text"), self.enterText),
			(_("Rotate right"), run(imaging.rotate, True)),
			(_("Rotate left"), run(imaging.rotate, False)),
			(_("Reduce the size"), self.chooseSize),
			(_("Change the quality of the jpg picture"), self.measureQualities),
			(_("Brighter"), run(imaging.enhance, "brightness", 1.15)),
			(_("Darker"), run(imaging.enhance, "brightness", 0.87)),
			(_("Sharper"), run(imaging.enhance, "sharpness", 1.6)),
			(_("Save a copy as jpg"), lambda: self.save(".jpg")),
			(_("Save a copy as png"), lambda: self.save(".png"))
		]
		self.choose(_("Select a function"), choices)

	def chooseArrow(self):
		from .imaging import arrow
		self.choose(_("Where should the arrow point to?"), [(text, lambda corner=corner: self.apply(arrow, self.area, corner)) for text, corner in (
			(_("Top left corner of the frame"), "tl"),
			(_("Top right corner of the frame"), "tr"),
			(_("Bottom left corner of the frame"), "bl"),
			(_("Bottom right corner of the frame"), "br")
		)])

	def chooseSize(self):
		from .imaging import shrink
		width, height = self.picture.size
		self.choose(_("Reduce the size"), [(f"{percent} %  ({width * percent // 100}x{height * percent // 100})", lambda percent=percent: self.apply(shrink, percent)) for percent in (75, 66, 50, 33, 25)])

	def measureQualities(self):
		"""Find out how large the file would be with every quality, then show the list."""
		if self.busy:
			return
		from .imaging import jpegSizes
		image = self.picture
		self.busy = True
		self["info"].setText(_("Please wait..."))

		def done(sizes, error):
			if self.closed:
				return
			self.busy = False
			self.showInfo()
			if error:
				self.session.open(MessageBox, _("The function failed:\n%s") % error, MessageBox.TYPE_ERROR, timeout=10)
				return
			self.choose(_("Change the quality of the jpg picture"), [(f"{quality} %  ({max(1, size // 1024)} KB)", lambda quality=quality: self.change(lambda image: image, quality)) for quality, size in zip(QUALITIES, sizes)])

		runInThread(lambda: jpegSizes(image, QUALITIES), done)

	def enterText(self):
		from .imaging import text as drawText
		self.session.openWithCallback(lambda content: content and self.apply(drawText, self.area, content), VirtualKeyBoard, title=_("Text at the top left corner of the frame"), text="")

	def save(self, extension=None):
		if self.busy or not self.picture:
			return
		from .imaging import saveImage
		name, oldExtension = splitext(basename(self.path))
		extension = extension or (".jpg" if self.quality else oldExtension.lower())  # The quality is only useful for jpg.
		target = uniquePath(dirname(self.path), f"{name}_edit", extension)
		image, quality = self.picture, self.quality or int(settings.jpegquality.value)
		self.busy = True
		self["info"].setText(_("Please wait..."))

		def done(result, error):
			if self.closed:
				return
			self.busy = False
			if error:
				self.session.open(MessageBox, _("The picture can't be saved:\n%s") % error, MessageBox.TYPE_ERROR, timeout=10)
				self.showInfo()
			else:
				self.close(target)

		runInThread(lambda: saveImage(image, target, quality), done)

	def cancel(self):
		if self.history:
			self.session.openWithCallback(lambda answer: answer and self.close(None), MessageBox, _("Really close without saving the changes?"), MessageBox.TYPE_YESNO)
		else:
			self.close(None)
