from os import W_OK, access, makedirs, statvfs
from os.path import isdir, ismount, join, realpath

from Components.config import ConfigDirectory, ConfigEnableDisable, ConfigInteger, ConfigLocations, ConfigSelection, ConfigSubsection, ConfigText, ConfigYesNo, choicesList, config
from Components.Harddisk import harddiskmanager
from keyids import KEYIDS

from . import _

FALLBACK_PATH = "/tmp"
INHIBIT_DIRS = ["/bin", "/boot", "/dev", "/etc", "/lib", "/proc", "/run", "/sbin", "/sys", "/usr", "/var"]
MIN_FREE_BYTES = 5 * 1024 * 1024
MIN_FREE_BYTES_BMP = 35 * 1024 * 1024  # 3840x2160 with 32 bits are 33 MB.
NO_BUTTON = "-1"
LONG_ONLY_BUTTONS = ("398", "399", "400")  # A short press of these keys is needed in nearly every screen.

BUTTONS = [
	("59", "F1"),
	("60", "F2"),
	("61", "F3"),
	("62", "F4"),
	("63", "F5"),
	("64", "F6"),
	("65", "F7"),
	("66", "F8"),
	("67", "F9"),
	("68", "F10"),
	("113", _("Mute")),
	("138", _("Help")),
	("167", _("Record")),
	("226", _("Media")),
	("227", _("Video mode")),
	("358", _("Info")),
	("362", _("Timer")),
	("365", _("EPG")),
	("366", _("PVR")),
	("370", _("Subtitle")),
	("377", _("TV")),
	("385", _("Radio")),
	("388", _("Text")),
	("390", _("AV")),
	("392", _("Audio")),
	("393", _("Video")),
	("395", _("List")),
	("398", _("Red")),
	("399", _("Green")),
	("400", _("Yellow")),
	("401", _("Blue")),
	("520", _("Portal"))
]
BUTTONS_OR_NONE = [(NO_BUTTON, _("None"))] + BUTTONS
BLOCKED_BUTTONS = (  # They are needed everywhere, or enigma2 already uses them before a long press is detected.
	1, 28, 116, 139, 158, 174, 352, 356,  # Esc, enter, power, menu, back, exit, ok and power2
	103, 105, 106, 108,  # Arrows
	*range(2, 12),  # Numbers
	104, 109, 114, 115, 402, 403  # Page, volume and channel
)


def buttonName(key):
	name = dict(BUTTONS).get(str(key))
	if name is None:
		name = next((name.partition("_")[2] for name, code in KEYIDS.items() if code == int(key)), str(key))
	return name


class ConfigButton(ConfigSelection):
	"""The list of the usual buttons, extended by the own button of the user."""

	def __init__(self, default):
		ConfigSelection.__init__(self, choices=list(BUTTONS_OR_NONE), default=default)

	def addButton(self, value):
		value = str(value)
		if value.isdecimal() and 0 < int(value) < 1000 and int(value) not in BLOCKED_BUTTONS and value not in dict(BUTTONS):
			self.choices = choicesList(BUTTONS_OR_NONE[:1] + [(value, _("Own button: %s") % buttonName(value))] + BUTTONS)

	def load(self):
		if self.saved_value is not None:
			self.addButton(self.saved_value)
		ConfigSelection.load(self)

	def setValue(self, value):
		self.addButton(value)
		ConfigSelection.setValue(self, value)

	value = property(ConfigSelection.getValue, setValue)


def storagePaths():
	"""Paths of all drives, without access to them: a sleeping or missing network drive would block enigma2."""
	paths = ["/media/hdd", "/media/usb"]
	paths += [partition.mountpoint.rstrip("/") for partition in harddiskmanager.getMountedPartitions() if partition.mountpoint]
	return [path for path in dict.fromkeys(paths) if path] + [FALLBACK_PATH]


def isMounted(path):  # A missing drive leaves an empty folder below /media, writing there would fill the flash.
	if f"/{path.strip('/').partition('/')[0]}" in INHIBIT_DIRS:  # OpenWebif accepts every text as path.
		return False
	path = realpath(path)
	if not path.startswith("/media/"):
		return isdir(path)
	isdir(join(path, "."))  # Network drives may be mounted with the first access.
	while path not in ("/", "/media"):
		if ismount(path):
			return True
		path = path.rpartition("/")[0] or "/"
	return False


def folderName():
	return settings.folder.value.strip().strip("/").replace("..", "")


def screenshotFolder():
	return join(settings.path.value or FALLBACK_PATH, folderName())


def writableFolder():
	"""Return the folder for the next file and whether it is only the replacement in /tmp."""
	needed = MIN_FREE_BYTES if settings.pictureformat.value else MIN_FREE_BYTES_BMP
	folder = screenshotFolder()
	if isMounted(settings.path.value or FALLBACK_PATH):
		try:
			makedirs(folder, exist_ok=True)
			status = statvfs(folder)
			if access(folder, W_OK) and status.f_bavail * status.f_frsize >= needed:
				return folder, False
		except OSError as err:
			print(f"[ShootYourScreen] Folder '{folder}' can't be used: {err}")
	folder = join(FALLBACK_PATH, folderName())
	makedirs(folder, exist_ok=True)
	return folder, True


config.plugins.shootyourscreen = ConfigSubsection()
settings = config.plugins.shootyourscreen
settings.enable = ConfigEnableDisable(default=True)
settings.switchhelp = ConfigYesNo(default=True)
settings.path = ConfigDirectory(default="/media/hdd")
settings.bookmarks = ConfigLocations(default=["/media/hdd", "/media/usb", FALLBACK_PATH])
settings.folder = ConfigText(default="screenshots", fixed_size=False)
settings.prefix = ConfigText(default="screenshot", fixed_size=False)
settings.maxfiles = ConfigSelection(default="0", choices=[("0", _("No limit"))] + [(str(count), str(count)) for count in (10, 20, 50, 100, 200, 500, 1000)])
settings.nameinfo = ConfigSelection(default="none", choices=[
	("none", _("Date and time only")),
	("service", _("Channel")),
	("event", _("Event")),
	("window", _("Window title"))
])
settings.pictureformat = ConfigSelection(default="-j", choices=[("", "bmp"), ("-j", "jpg"), ("-p", "png")])
settings.jpegquality = ConfigSelection(default="100", choices=["10", "20", "40", "60", "80", "90", "100"])
settings.picturetype = ConfigSelection(default="all", choices=[("all", _("OSD + Video")), ("-v", _("Video")), ("-o", _("OSD"))])
settings.picturesize = ConfigSelection(default="default", choices=[("default", _("Skin resolution"))] + [(f"-r {width}", str(width)) for width in (400, 480, 576, 600, 720, 800, 960, 1280, 1920, 2560, 3840)])
settings.keepaspect = ConfigYesNo(default=False)
settings.letterbox = ConfigYesNo(default=False)
settings.bicubic = ConfigYesNo(default=False)
settings.cropwindow = ConfigYesNo(default=False)
settings.delay = ConfigInteger(default=0, limits=(0, 30))
settings.animation = ConfigYesNo(default=True)
settings.preview = ConfigYesNo(default=False)
settings.timeout = ConfigSelection(default="3", choices=[(str(seconds), _("%d seconds") % seconds) for seconds in (3, 5, 10)] + [("off", _("no message")), ("0", _("no timeout"))])
settings.buttonchoice = ConfigButton(default="138")
settings.buttonvideo = ConfigButton(default=NO_BUTTON)
settings.buttonosd = ConfigButton(default=NO_BUTTON)
settings.buttonlcd = ConfigButton(default=NO_BUTTON)
settings.buttonpip = ConfigButton(default=NO_BUTTON)
settings.buttonrecord = ConfigButton(default=NO_BUTTON)
settings.recordmode = ConfigSelection(default="all", choices=[("all", _("OSD + Video")), ("tv", _("Video")), ("osd", _("OSD"))])
settings.recordlength = ConfigSelection(default="10", choices=[(str(minutes), _("%d minutes") % minutes) for minutes in (5, 10, 30, 60)])
settings.extensions = ConfigYesNo(default=False)
