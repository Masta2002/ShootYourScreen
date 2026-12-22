"""Picture and position of the small picture.

grab could read the second decoder ("-i 1"), but with the driver of the Vu+ Uno 4K SE this returns a black picture and
stops the small picture. So its picture is taken from the stream server of enigma2.
"""
from os.path import exists
from shlex import quote

FFMPEG = "/usr/bin/ffmpeg"
STREAM = "http://127.0.0.1:8001/"
PIP_PROC = "/proc/stb/vmpeg/1"
PIP_SIZE = (720, 576)  # The positions of video windows always use this size.


def activePip(session):
	pip = getattr(session, "pip", None) if getattr(session, "pipshown", False) else None
	return pip if pip and getattr(pip, "pipservice", None) else None


def streamUrl(reference):
	"""Return the address of a channel at the stream server, None for streams and recordings."""
	fields = reference.split(":")
	if len(fields) < 10 or fields[0] != "1" or (len(fields) > 10 and fields[10]):
		return None
	return f"{STREAM}{':'.join(fields[:10])}:"


def pipCommand(session, path):
	"""Return the command that saves the small picture, None when it is not possible."""
	pip = activePip(session)
	if not pip or not exists(FFMPEG):
		return None
	reference = pip.getCurrentServiceReference() if hasattr(pip, "getCurrentServiceReference") else pip.getCurrentService()
	url = streamUrl(reference.toString()) if reference else None
	if not url:
		return None
	return f"{FFMPEG} -nostdin -v error -analyzeduration 1000000 -probesize 3000000 -skip_frame nokey -i {quote(url)} -an -sn -dn -frames:v 1 -vf scale=iw*sar:ih,setsar=1 -compression_level 1 -y {quote(path)}"


def readProc(path):
	try:
		with open(path) as file:
			return file.read().strip()
	except OSError:
		return ""


def pipArea(session):
	"""Return left, top, width and height as fractions of the screen, None when there is no small picture on it."""
	pip = activePip(session)
	if not pip or pip.getMode() == "external" or readProc(f"{PIP_PROC}/visible") in ("0", "00000000"):
		return None
	try:
		area = [int(readProc(f"{PIP_PROC}/dst_{name}"), 16) for name in ("left", "top", "width", "height")]
	except ValueError:
		area = []
	if not area or area[2] < 1 or area[3] < 1:
		area = [*pip.getPosition(), *pip.getSize()]
	if area[2] < 1 or area[3] < 1:
		return None
	return tuple(value / PIP_SIZE[index % 2] for index, value in enumerate(area))
