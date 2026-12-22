from os import listdir, rename
from os.path import basename, dirname, exists, getmtime, isfile, join, splitext
from time import localtime, strftime
from enigma import ePicLoad, eTimer

from Components.ActionMap import HelpableActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.Sources.StaticText import StaticText
from Screens.ChoiceBox import ChoiceBox
from Screens.HelpMenu import HelpableScreen
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.VirtualKeyBoard import VirtualKeyBoard

from . import _
from .editor import ScreenshotEditor
from .settings import FALLBACK_PATH, folderName, screenshotFolder
from .tools import cleanName, removeFile, scaledSkin, sizeText

PICTURES = (".jpg", ".jpeg", ".png", ".bmp", ".gif")
EDITABLE = (".jpg", ".jpeg", ".png", ".bmp")


def screenshotFiles():
	files = []
	for folder in dict.fromkeys((screenshotFolder(), join(FALLBACK_PATH, folderName()))):
		try:
			for name in listdir(folder):
				path = join(folder, name)
				if splitext(name)[1].lower() in PICTURES and isfile(path):
					files.append((getmtime(path), path))
		except OSError:
			continue  # The folder doesn't exist before the first screenshot.
	return [path for changed, path in sorted(files, reverse=True)]


class PictureView:
	"""Decodes pictures in the background and shows them in self["picture"]."""

	def initPicture(self):
		self["picture"] = Pixmap()
		self.picload = ePicLoad()
		self.picload.PictureData.get().append(self.pictureDecoded)
		self.decoding = False
		self.waiting = []  # At most one entry, None clears the picture.
		self.onLayoutFinish.append(self.setPicturePara)
		self.onClose.append(self.closePicture)

	def setPicturePara(self):
		size = self["picture"].instance.size()
		self.picload.setPara((size.width(), size.height(), 1, 1, False, 1, "#00000000"))

	def showPicture(self, path):
		if self.decoding:
			self.waiting = [path]
			return
		self.waiting = []
		self["picture"].hide()
		if path:
			self.decoding = self.picload.startDecode(path) == 0

	def pictureDecoded(self, info=None):
		if self.picload is None:
			return
		self.decoding = False
		picture = self.picload.getData()
		if self.waiting:
			self.showPicture(self.waiting[0])
		elif picture is not None:
			self["picture"].instance.setPixmap(picture)
			self["picture"].show()

	def closePicture(self):
		self.picload.PictureData.get().remove(self.pictureDecoded)
		self.picload = None


class ScreenshotViewer(Screen, HelpableScreen, PictureView):
	skin = """
	<screen name="ScreenshotViewer" position="0,0" size="1280,720" flags="wfNoBorder" backgroundColor="#00000000">
		<widget name="picture" position="0,0" size="1280,660" />
		<widget source="info" render="Label" position="20,665" size="620,45" font="Regular;18" valign="center" transparent="1" />
		<widget source="key_red" render="Label" position="660,670" size="190,35" backgroundColor="#009f1313" font="Regular;20" halign="center" valign="center" />
		<widget source="key_green" render="Label" position="860,670" size="190,35" backgroundColor="#001f771f" font="Regular;20" halign="center" valign="center" />
		<widget source="key_yellow" render="Label" position="1060,670" size="190,35" backgroundColor="#00a08500" font="Regular;20" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session, path):
		self.skin = scaledSkin(self.skin)
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.setTitle(_("Screenshot"))
		self.path = path
		self.initPicture()
		self["info"] = StaticText(f"{basename(path)} ({sizeText(path)})" if exists(path) else "")
		self["key_red"] = StaticText(_("Delete"))
		self["key_green"] = StaticText(_("Keep"))
		self["key_yellow"] = StaticText(_("Edit"))
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions"], {
			"ok": (self.close, _("Keep the picture")),
			"cancel": (self.close, _("Keep the picture")),
			"green": (self.close, _("Keep the picture")),
			"red": (self.discard, _("Delete the picture")),
			"yellow": (self.edit, _("Edit the picture"))
		}, prio=0)
		self.onLayoutFinish.append(self.layoutFinished)

	def layoutFinished(self):
		self.showPicture(self.path)

	def discard(self):
		if removeFile(self.path):
			self.close()
		else:
			self.session.open(MessageBox, _("The file can't be deleted."), MessageBox.TYPE_ERROR, timeout=5)

	def edit(self):
		self.session.openWithCallback(self.edited, ScreenshotEditor, self.path)

	def edited(self, path=None):
		if path:
			self.close()


class ScreenshotGallery(Screen, HelpableScreen, PictureView):
	skin = """
	<screen name="ScreenshotGallery" position="center,center" size="1180,620">
		<widget name="list" position="10,10" size="560,540" font="Regular;20" itemHeight="30" scrollbarMode="showOnDemand" />
		<widget name="picture" position="590,10" size="580,330" />
		<widget name="info" position="590,355" size="580,195" font="Regular;20" />
		<widget source="key_red" render="Label" position="10,570" size="200,40" backgroundColor="#009f1313" font="Regular;20" halign="center" valign="center" />
		<widget source="key_green" render="Label" position="220,570" size="200,40" backgroundColor="#001f771f" font="Regular;20" halign="center" valign="center" />
		<widget source="key_yellow" render="Label" position="430,570" size="200,40" backgroundColor="#00a08500" font="Regular;20" halign="center" valign="center" />
		<widget source="key_blue" render="Label" position="640,570" size="200,40" backgroundColor="#0018188b" font="Regular;20" halign="center" valign="center" />
		<widget source="key_menu" render="Label" position="1080,570" size="90,40" font="Regular;20" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session):
		self.skin = scaledSkin(self.skin)
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.setTitle(_("Screenshots"))
		self.files = []
		self.marked = set()
		self.initPicture()
		self["list"] = MenuList([])
		self["info"] = Label()
		self["key_red"] = StaticText(_("Delete"))
		self["key_green"] = StaticText(_("Edit"))
		self["key_yellow"] = StaticText(_("Mark"))
		self["key_blue"] = StaticText(_("Rename"))
		self["key_menu"] = StaticText(_("MENU"))
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions", "MenuActions"], {
			"ok": (self.showFull, _("Show the picture on the full screen")),
			"cancel": (self.close, _("Close the list")),
			"red": (self.delete, _("Delete the marked pictures or the current one")),
			"green": (self.edit, _("Edit the picture")),
			"yellow": (self.mark, _("Mark or unmark the picture")),
			"blue": (self.rename, _("Rename the picture")),
			"menu": (self.menu, _("Open the menu"))
		}, prio=0)
		self.timer = eTimer()
		self.timer.callback.append(self.showCurrent)
		self.onLayoutFinish.append(self.layoutFinished)
		self.onClose.append(self.timer.stop)

	def layoutFinished(self):
		self["list"].onSelectionChanged.append(self.selectionChanged)
		self.reload()

	def reload(self, path=None):
		index = self["list"].getSelectedIndex()
		self.files = screenshotFiles()
		self.marked.intersection_update(self.files)
		self.updateList()
		if self.files:
			self["list"].moveToIndex(self.files.index(path) if path in self.files else max(0, min(index, len(self.files) - 1)))
		self.selectionChanged()

	def updateList(self):
		index = self["list"].getSelectedIndex()
		self["list"].setList([(f"{'[x] ' if path in self.marked else ''}{basename(path)}", path) for path in self.files])
		if self.files:
			self["list"].moveToIndex(max(0, min(index, len(self.files) - 1)))

	def current(self):
		entry = self["list"].getCurrent() if self.files else None
		return entry[1] if entry else None

	def selectionChanged(self):
		path = self.current()
		if path and exists(path):
			info = [dirname(path), strftime("%Y-%m-%d %H:%M:%S", localtime(getmtime(path))), sizeText(path)]
			if self.marked:
				info.append(_("%d marked") % len(self.marked))
			self["info"].setText("\n".join(info))
		else:
			self["info"].setText(_("There are no screenshots yet."))
		self.timer.start(200, True)  # Don't decode every picture while scrolling.

	def showCurrent(self):
		self.showPicture(self.current())

	def mark(self):
		path = self.current()
		if path:
			self.marked.symmetric_difference_update((path,))
			self.updateList()
			self["list"].moveToIndex(min(self.files.index(path) + 1, len(self.files) - 1))
			self.selectionChanged()

	def markAll(self):
		self.marked = set() if self.marked else set(self.files)
		self.updateList()
		self.selectionChanged()

	def delete(self):
		paths = [path for path in self.files if path in self.marked] or [path for path in (self.current(),) if path]
		if not paths:
			return
		question = _("Delete %d pictures?") % len(paths) if len(paths) > 1 else _("Delete this picture?\n%s") % basename(paths[0])

		def confirmed(answer):
			if answer:
				failed = [path for path in paths if not removeFile(path)]
				self.marked.clear()
				self.reload()
				if failed:
					self.session.open(MessageBox, _("%d files can't be deleted.") % len(failed), MessageBox.TYPE_ERROR, timeout=5)

		self.session.openWithCallback(confirmed, MessageBox, question, MessageBox.TYPE_YESNO, default=False)

	def rename(self):
		path = self.current()
		if not path:
			return
		name, extension = splitext(basename(path))

		def entered(text):
			text = cleanName(text, 200)
			if not text or text == name:
				return
			target = join(dirname(path), f"{text}{extension}")
			if exists(target):
				self.session.open(MessageBox, _("A file with this name already exists."), MessageBox.TYPE_ERROR, timeout=5)
				return
			try:
				rename(path, target)
			except OSError as err:
				self.session.open(MessageBox, _("The file can't be renamed:\n%s") % err.strerror, MessageBox.TYPE_ERROR, timeout=5)
				return
			self.reload(target)

		self.session.openWithCallback(entered, VirtualKeyBoard, title=_("New name for the picture"), text=name)

	def edit(self):
		path = self.current()
		if not path:
			return
		if splitext(path)[1].lower() not in EDITABLE:
			self.session.open(MessageBox, _("This format can't be edited."), MessageBox.TYPE_INFO, timeout=5)
			return
		self.session.openWithCallback(self.reload, ScreenshotEditor, path)

	def pictureEntries(self):  # The picture player expects the entries of a file list.
		return [((path, False, False, None, basename(path), 0), None) for path in self.files]

	def showFull(self):
		self.openPlayer("Pic_Full_View")

	def showThumbs(self):
		self.openPlayer("Pic_Thumb")

	def openPlayer(self, name):
		if not self.current():
			return
		index = self["list"].getSelectedIndex()
		try:
			from Plugins.Extensions.PicturePlayer import ui
		except ImportError:  # Every image can remove the picture player.
			self.session.openWithCallback(lambda *args: self.reload(), ScreenshotViewer, self.current())
			return
		self.session.openWithCallback(self.playerClosed, getattr(ui, name), self.pictureEntries(), index, dirname(self.current()))

	def playerClosed(self, index=None):
		if isinstance(index, int) and 0 <= index < len(self.files):
			self["list"].moveToIndex(index)

	def menu(self):
		choices = [
			(_("Show thumbnails"), self.showThumbs),
			(_("Show the pictures on the full screen"), self.showFull),
			(_("Remove all marks") if self.marked else _("Mark all"), self.markAll)
		]
		self.session.openWithCallback(lambda choice: choice and choice[1](), ChoiceBox, title=_("Screenshots"), list=choices)
