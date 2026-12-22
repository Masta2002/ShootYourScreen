###########################################
# maintainer: <plnick@vuplus-support.org> #
##    http://www.vuplus-support.org      ##
###########################################

# This plugin is free software, you are allowed to
# modify it (if you keep the license),
# but you are not allowed to distribute/publish
# it without source code (this version and your modifications).
# This means you also have to distribute
# source code of your modifications.

from Plugins.Plugin import PluginDescriptor
from Screens.ChoiceBox import ChoiceBox
from Screens.LocationBox import LocationBox
from Screens.Setup import Setup

from . import PluginLanguageDomain, _
from .capture import MODE_ALL, MODE_LCD, MODE_OSD, MODE_PIP, MODE_VIDEO, screenshotCapture
from .gallery import ScreenshotGallery
from .settings import FALLBACK_PATH, INHIBIT_DIRS, settings, storagePaths
from .video import RECORD_ALL, RECORD_OSD, RECORD_TV, screenRecorder

TELETEXT_DELAY = 10  # Seconds.
MENU_CLOSE_DELAY = 800  # ms, the menu must be gone before the screenshot is taken.


class ShootYourScreenSetup(Setup):
	def __init__(self, session):
		Setup.__init__(self, session, "ShootYourScreen", "Extensions/ShootYourScreen", PluginLanguageDomain)  # No keywords, updatepot.sh searches for the assignment of the domain.

	def keyDefault(self):  # The method of enigma2 can't handle headings.
		for item in self["config"].getList():
			if len(item) > 1:
				item[1].value = item[1].default
		self.createSetup()

	def keySelect(self):
		if not self.selectPath():
			Setup.keySelect(self)

	def keyOK(self):  # openHDF uses this method instead of keySelect.
		if not self.selectPath():
			Setup.keyOK(self)

	def selectPath(self):
		current = self["config"].getCurrent()
		if not current or len(current) < 2 or current[1] is not settings.path:
			return False
		settings.bookmarks.value = list(dict.fromkeys(settings.bookmarks.value + storagePaths()))
		self.session.openWithCallback(
			self.pathSelected, LocationBox,
			text=_("Select the path for screenshots"),
			currDir=f"{(settings.path.value or FALLBACK_PATH).rstrip('/')}/",
			bookmarks=settings.bookmarks,
			editDir=True,
			inhibitDirs=INHIBIT_DIRS
		)
		return True

	def pathSelected(self, path):
		if path:
			settings.path.value = path.rstrip("/") or FALLBACK_PATH
			self["config"].invalidateCurrent()
			self.changedEntry()


def openMenu(session, **kwargs):
	def selected(choice):
		if choice:
			choice[1]()

	def capture(mode, minDelay=MENU_CLOSE_DELAY):
		return lambda: screenshotCapture.capture(mode, minDelay=minDelay)

	def record():
		choices = [(_("OSD + Video"), RECORD_ALL), (_("Video"), RECORD_TV), (_("OSD"), RECORD_OSD)]
		title = _("What should be recorded?\nThe button for screenshots or this menu ends the recording.")
		session.openWithCallback(lambda choice: choice and screenRecorder.toggle(choice[1], MENU_CLOSE_DELAY), ChoiceBox, title=title, list=choices)

	if screenRecorder.active:
		screenRecorder.toggle()
		return
	choices = [
		(_("Screenshot of OSD and video"), capture(MODE_ALL)),
		(_("Screenshot of the video"), capture(MODE_VIDEO)),
		(_("Screenshot of the OSD"), capture(MODE_OSD)),
		(_("Screenshot of the front display"), capture(MODE_LCD)),
		(_("Screenshot in %d seconds, for example of the teletext") % TELETEXT_DELAY, capture(MODE_ALL, TELETEXT_DELAY * 1000))
	]
	if getattr(session, "pipshown", False):
		choices.append((_("Screenshot of picture in picture"), capture(MODE_PIP)))
	choices.append((_("Record a video"), record))
	choices.append((_("Show screenshots"), lambda: session.open(ScreenshotGallery)))
	choices.append((_("Settings"), lambda: session.open(ShootYourScreenSetup)))
	session.openWithCallback(selected, ChoiceBox, title="ShootYourScreen", list=choices)


def takeScreenshot(session, **kwargs):
	screenshotCapture.capture(minDelay=MENU_CLOSE_DELAY)


def openGallery(session, **kwargs):
	session.open(ScreenshotGallery)


def autostart(reason, **kwargs):
	if reason == 0 and "session" in kwargs:
		screenshotCapture.start(kwargs["session"])


def Plugins(**kwargs):
	descriptors = [
		PluginDescriptor(where=PluginDescriptor.WHERE_SESSIONSTART, fnc=autostart),
		PluginDescriptor(name="ShootYourScreen", description=_("make Screenshots"), where=PluginDescriptor.WHERE_PLUGINMENU, icon="shootyourscreen.png", fnc=openMenu)
	]
	if hasattr(PluginDescriptor, "WHERE_BUTTONSETUP"):  # Not available in openHDF.
		descriptors.append(PluginDescriptor(name=_("Take a screenshot"), description=_("make Screenshots"), where=PluginDescriptor.WHERE_BUTTONSETUP, fnc=takeScreenshot))
		descriptors.append(PluginDescriptor(name=_("Show screenshots"), description=_("make Screenshots"), where=PluginDescriptor.WHERE_BUTTONSETUP, fnc=openGallery))
	if settings.extensions.value:
		descriptors.append(PluginDescriptor(name="ShootYourScreen", description=_("make Screenshots"), where=PluginDescriptor.WHERE_EXTENSIONSMENU, fnc=openMenu))
	return descriptors
