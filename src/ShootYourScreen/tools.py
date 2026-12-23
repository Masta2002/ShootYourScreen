from os import listdir, remove
from os.path import exists, getmtime, getsize, join
from re import compile as compilePattern, escape, sub

from enigma import eRCInput, getDesktop
from twisted.internet import reactor

from . import _

PNG_END = b"IEND\xaeB`\x82"
JPEG_END = b"\xff\xd9"


def screenLocked():
	"""Plugins like the teletext draw on their own and enigma2 gets no keys until they are closed."""
	return bool(eRCInput.getInstance().islocked())


def scaledSkin(skin):
	"""Scale a skin made for 1280x720 to the size of the screen, openHDF can't do that by itself.

	The other images use the resolution to scale it again when openATV changes the skin without a restart.
	"""
	desktop = getDesktop(0).size()
	factor = desktop.width() / 1280

	def scaleNumbers(match):
		return match[1] + sub(r"\d+", lambda number: str(round(int(number[0]) * factor)), match[2])

	skin = sub(r'(\b(?:position|size|itemHeight|borderWidth|font)="(?:\w+;)?)([^"]*)', scaleNumbers, skin)
	return skin.replace("<screen ", f'<screen resolution="{desktop.width()},{desktop.height()}" ', 1)


def runInThread(work, done):
	"""Run work() outside of the GUI thread, then done(result, error) inside of it."""
	def run():
		result = error = None
		try:
			result = work()
		except Exception as err:
			print(f"[ShootYourScreen] Error: {err!r}")
			error = err
		reactor.callFromThread(done, result, error)

	reactor.callInThread(run)


def cleanName(text, maxBytes=100):
	text = sub(r"[\x00-\x1f\x7f-\x9f\\/:*?\"<>|'`$]", "", text or "")
	text = sub(r"\s+", "_", text.strip()).strip("._")
	return text.encode("UTF-8")[:maxBytes].decode("UTF-8", "ignore")


def uniquePath(folder, name, extension):
	path = join(folder, f"{name}{extension}")
	count = 2
	while exists(path):
		path = join(folder, f"{name}_{count}{extension}")
		count += 1
	return path


def removeFile(path):
	try:
		remove(path)
		return True
	except OSError as err:
		print(f"[ShootYourScreen] '{path}' can't be removed: {err}")
		return False


def removeOldest(folder, prefix, limit, newest):
	"""Keep only the given number of screenshots. Files that don't have the name of a new screenshot are never touched."""
	start = f"{escape(prefix)}_" if prefix else ""
	pattern = compilePattern(rf"{start}(?:.*_)?\d{{4}}-\d\d-\d\d_\d\d-\d\d-\d\d(?:_\d+)?\.(?:jpg|png|bmp)")
	files = []
	for name in listdir(folder):
		path = join(folder, name)
		if path != newest and pattern.fullmatch(name):
			files.append((getmtime(path), path))
	files.sort(reverse=True)
	for changed, path in files[limit - 1:]:
		if removeFile(path):
			print(f"[ShootYourScreen] Removed the old screenshot '{path}'.")


def pillowText():
	return _("This function needs Pillow, which is missing on this receiver. Install it in a terminal with:\n%s\nThen restart the GUI.") % "opkg update && opkg install python3-pillow"


def sizeText(path):
	return f"{max(1, getsize(path) // 1024)} KB"


def isComplete(path):
	"""grab reports success even if the drive ran full while it was writing."""
	try:
		with open(path, "rb") as file:
			header = file.read(30)
			size = file.seek(0, 2)
			if header[:2] == b"BM" and len(header) == 30:
				width, height, bits = (int.from_bytes(header[start:end], "little") for start, end in ((18, 22), (22, 26), (28, 30)))
				return size >= 54 + width * height * bits // 8
			file.seek(max(0, size - 8))
			return file.read().endswith((PNG_END, JPEG_END))
	except OSError:
		return False
