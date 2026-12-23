from enigma import eTimer

from Components.Label import Label
from Screens.Screen import Screen

from . import _
from .capture import FLAG_BREAK, FLAG_MAKE, screenshotCapture
from .settings import BLOCKED_BUTTONS, buttonName
from .tools import scaledSkin

KEY_EXIT = 174
TIMEOUT = 20  # Seconds


class ButtonCapture(Screen):
	"""Waits for a button of the remote control and closes with its code, or with None."""

	skin = """
	<screen name="ShootYourScreenButton" position="center,center" size="760,200">
		<widget name="text" position="20,20" size="720,160" font="Regular;24" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session, title):
		self.skin = scaledSkin(self.skin)
		Screen.__init__(self, session)
		self.setTitle(title)
		self["text"] = Label(_("Press the button that you want to use.\n\nEXIT: Cancel"))
		self.pressed = None
		self.timer = eTimer()
		self.timer.callback.append(self.cancel)
		self.onLayoutFinish.append(self.layoutFinished)
		self.onClose.append(self.cleanup)

	def layoutFinished(self):
		screenshotCapture.learner = self.keyPressed
		self.timer.start(TIMEOUT * 1000, True)

	def cleanup(self):
		self.timer.stop()
		screenshotCapture.learner = None

	def cancel(self):
		self.close(None)

	def keyPressed(self, key, flag):
		"""Gets all keys before enigma2. The end of the press counts, so nothing of it reaches the next screen."""
		if flag == FLAG_MAKE:
			self.pressed = key
		elif flag == FLAG_BREAK and self.pressed == key:  # The button that opened this screen can still be released.
			self.pressed = None
			if key == KEY_EXIT:
				self.close(None)
			elif key in BLOCKED_BUTTONS:
				text = _("The button %s is needed for other functions. Press another one.\n\nEXIT: Cancel")
				self["text"].setText(text % buttonName(key))
				self.timer.start(TIMEOUT * 1000, True)
			else:
				self.close(str(key))
