from enigma import ePoint, eRCInput, eSize, eTimer, gRGB, getDesktop

from Components.Label import Label
from Screens.Screen import Screen

from .gallery import PictureView
from .tools import scaledSkin

FLASH_TIME = 120  # ms
STEP_TIME = 40  # ms
STEPS = 8
STAY_TIME = 2500  # ms


def screenLocked():
	"""Plugins like the teletext draw on their own and enigma2 gets no keys until they are closed."""
	return bool(eRCInput.getInstance().islocked())


class ScreenshotFeedback(Screen, PictureView):
	"""Flash the screen, then shrink the picture into the corner. The screen is only shown, so all keys keep working."""

	skin = """
	<screen name="ScreenshotFeedback" position="0,0" size="1280,720" flags="wfNoBorder" backgroundColor="#00ffffff" zPosition="100">
		<widget name="picture" position="0,0" size="640,360" />
		<widget name="name" position="0,0" size="320,24" font="Regular;15" foregroundColor="#00000000" backgroundColor="#00ffffff" halign="center" valign="center" noWrap="1" />
	</screen>"""

	def __init__(self, session, finished):
		self.skin = scaledSkin(self.skin)
		Screen.__init__(self, session)
		self.finished = finished  # Called with the path when the picture can't be shown.
		self["name"] = Label("")
		self.initPicture()
		self.path = None
		self.aspect = None
		self.flashing = False
		self.last = False
		self.clearing = False
		self.step = 0
		self.timer = eTimer()
		self.timer.callback.append(self.nextStep)
		self.onLayoutFinish.append(self.layoutFinished)
		self.onClose.append(self.timer.stop)

	def layoutFinished(self):
		self["picture"].instance.setScale(1)
		self["picture"].hide()
		self["name"].hide()

	def flash(self):
		self.flashing = True
		size = getDesktop(0).size()
		self.place(0, 0, size.width(), size.height())
		self.show()
		self.timer.start(FLASH_TIME, True)

	def showResult(self, path, name=""):  # Without a path only the flash is finished.
		self.path = path
		self["name"].setText(name)
		if path:
			self.showPicture(path)
			if not self.decoding:
				self.finished(path)
		elif self.flashing:
			self.last = True
		else:
			self.finished(None)

	def pictureDecoded(self, info=None):
		if self.picload is None or self.clearing:
			return
		self.decoding = False
		picture = self.picload.getData()
		if picture is None or not picture.size().width():
			self.finished(self.path)
			return
		self.aspect = picture.size().height() / picture.size().width()
		self["picture"].instance.setPixmap(picture)
		if not self.flashing:
			self.shrink()

	def nextStep(self):
		if self.clearing:
			self.finished(None)
		elif self.flashing:
			self.flashing = False
			self.hide()
			if self.last:
				self.finished(None)
			elif self.aspect:
				self.shrink()
		elif self.step < STEPS:
			self.shrink()
		else:
			self.wipe()

	def shrink(self):
		self.step += 1
		desktop = getDesktop(0).size()
		width, height = desktop.width(), desktop.height()
		border = max(2, width // 320)
		rest = ((STEPS - self.step) / (STEPS - 1)) ** 2  # Starts fast and gets slower.
		pictureWidth = round(width * (0.25 + 0.4 * rest))
		pictureHeight = max(1, round(pictureWidth * self.aspect))
		maxHeight = round(height * (0.35 + 0.4 * rest))
		if pictureHeight > maxHeight:
			pictureWidth, pictureHeight = max(1, round(maxHeight / self.aspect)), maxHeight
		final = self.step == STEPS
		nameHeight = self["name"].instance.size().height() if final else 0
		windowWidth, windowHeight = pictureWidth + 2 * border, pictureHeight + 2 * border + nameHeight
		margin = width // 32
		left = round(margin + ((width - windowWidth) / 2 - margin) * rest)
		bottom = round(margin + ((height - windowHeight) / 2 - margin) * rest)
		self.place(left, height - bottom - windowHeight, windowWidth, windowHeight)
		self["picture"].instance.move(ePoint(border, border))
		self["picture"].instance.resize(eSize(pictureWidth, pictureHeight))
		self["picture"].show()
		if final:
			self["name"].instance.move(ePoint(border, border + pictureHeight))
			self["name"].instance.resize(eSize(pictureWidth, nameHeight))
			self["name"].show()
		self.show()
		self.timer.start(STAY_TIME if final else STEP_TIME, True)

	def wipe(self):
		"""Some receivers leave a thin line around a closed window, a slightly larger transparent one removes it."""
		self.clearing = True
		position, size = self.instance.position(), self.instance.size()
		self["picture"].hide()
		self["name"].hide()
		self.instance.setBackgroundColor(gRGB(0xFF000000))
		self.place(position.x() - 2, position.y() - 2, size.width() + 4, size.height() + 4)
		self.timer.start(STEP_TIME, True)

	def place(self, x, y, width, height):
		self.instance.move(ePoint(x, y))
		self.instance.resize(eSize(width, height))
