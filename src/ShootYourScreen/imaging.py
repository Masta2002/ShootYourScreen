"""Picture functions, they need Pillow and nothing from enigma2."""
from io import BytesIO
from os import remove, replace
from os.path import exists, splitext

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

FONTS = ("/usr/share/fonts/nmsbd.ttf", "/usr/share/fonts/LiberationSans-Bold.ttf", "/usr/share/fonts/ae_AlMateen.ttf")
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".bmp": "BMP"}


def loadImage(path):
	with Image.open(path) as image:
		image.load()
		if image.mode in ("RGB", "RGBA"):
			return image
		return image.convert("RGBA" if image.mode in ("LA", "PA") or "transparency" in image.info else "RGB")


def jpegOptions(quality):
	return {"quality": min(quality, 95), "subsampling": 0 if quality >= 90 else 2}


def jpegData(image, quality):
	"""The same data that saveImage writes into a jpg file."""
	buffer = BytesIO()
	onBlack(image).save(buffer, "JPEG", **jpegOptions(quality))
	return buffer.getvalue()


def jpegSizes(image, qualities):
	return [len(jpegData(image, quality)) for quality in qualities]


def saveImage(image, path, quality=90):
	kind = FORMATS[splitext(path)[1].lower()]
	if kind != "PNG" and image.mode != "RGB":
		image = onBlack(image)
	options = {"JPEG": jpegOptions(quality), "PNG": {"compress_level": 3}}.get(kind, {})
	part = f"{path}.part"
	try:
		image.save(part, kind, **options)
		replace(part, path)
	finally:
		if exists(part):
			remove(part)


def onBlack(image):
	if image.mode == "RGB":
		return image
	if image.mode != "RGBA":
		return image.convert("RGB")
	result = Image.new("RGB", image.size)
	result.paste(image, mask=image.getchannel("A"))
	return result


def clampArea(area, size):
	left, top, right, bottom = area
	left, right = sorted((max(0, min(left, size[0])), max(0, min(right, size[0]))))
	top, bottom = sorted((max(0, min(top, size[1])), max(0, min(bottom, size[1]))))
	return left, top, right, bottom


def cropToWindow(path, window, quality=90):
	x, y, width, height, desktopWidth, desktopHeight = window
	image = loadImage(path)
	scaleX, scaleY = image.width / desktopWidth, image.height / desktopHeight
	area = clampArea((round(x * scaleX), round(y * scaleY), round((x + width) * scaleX), round((y + height) * scaleY)), image.size)
	if area[2] > area[0] and area[3] > area[1]:
		saveImage(image.crop(area), path, quality)


def renderCanvas(image, size, path):
	"""Write the picture for the editor and return its position and size on the screen."""
	scale = min(size[0] / image.width, size[1] / image.height)
	width, height = max(1, round(image.width * scale)), max(1, round(image.height * scale))
	left, top = (size[0] - width) // 2, (size[1] - height) // 2
	canvas = Image.new("RGB", size)
	canvas.paste(onBlack(image).resize((width, height), Image.Resampling.BILINEAR), (left, top))
	canvas.save(path, "JPEG", quality=90)
	return left, top, width, height


def renderResult(image, size, path, quality=None):
	"""Like renderCanvas, but with the look of the given jpg quality. Also returns the size of that jpg file."""
	if quality is None:
		return renderCanvas(image, size, path), None
	data = jpegData(image, quality)
	return renderCanvas(loadImage(BytesIO(data)), size, path), len(data)


def crop(image, area):
	return image.crop(area)


def rotate(image, clockwise):
	return image.transpose(Image.Transpose.ROTATE_270 if clockwise else Image.Transpose.ROTATE_90)


def shrink(image, percent):
	return image.resize((max(1, image.width * percent // 100), max(1, image.height * percent // 100)), Image.Resampling.LANCZOS)


def pixelate(image, area):
	result = image.copy()
	part = image.crop(area)
	block = max(12, min(part.size) // 4)  # Large blocks, so that text can't be read any more.
	small = part.resize((max(1, part.width // block), max(1, part.height // block)), Image.Resampling.BOX)
	result.paste(small.resize(part.size, Image.Resampling.NEAREST), area[:2])
	return result


def blacken(image, area):
	result = image.copy()
	ImageDraw.Draw(result).rectangle((area[0], area[1], area[2] - 1, area[3] - 1), fill="black")
	return result


def lineWidth(image):
	return max(3, image.height // 180)


def frame(image, area):
	result = image.copy()
	ImageDraw.Draw(result).rectangle((area[0], area[1], area[2] - 1, area[3] - 1), outline="red", width=lineWidth(image))
	return result


def arrow(image, area, corner):
	"""Draw an arrow through the area, corner is the one it points to, for example "tl" for top left."""
	result = image.copy()
	left, top, right, bottom = area
	tipX, startX = (left, right) if "l" in corner else (right, left)
	tipY, startY = (top, bottom) if "t" in corner else (bottom, top)
	length = max(1.0, ((tipX - startX) ** 2 + (tipY - startY) ** 2) ** 0.5)
	dirX, dirY = (tipX - startX) / length, (tipY - startY) / length
	width = lineWidth(image)
	head = min(width * 5, length)
	baseX, baseY = tipX - dirX * head, tipY - dirY * head
	draw = ImageDraw.Draw(result)
	draw.line((startX, startY, baseX, baseY), fill="red", width=width)
	draw.polygon(((tipX, tipY), (baseX - dirY * head / 2, baseY + dirX * head / 2), (baseX + dirY * head / 2, baseY - dirX * head / 2)), fill="red")
	return result


def text(image, area, content):
	result = image.copy()
	size = max(12, image.height // 22)
	font = next((ImageFont.truetype(name, size) for name in FONTS if exists(name)), None) or ImageFont.load_default(size)
	ImageDraw.Draw(result).text(area[:2], content, fill="red", font=font, stroke_width=max(1, size // 14), stroke_fill="white")
	return result


def enhance(image, kind, factor):
	enhancer = {"brightness": ImageEnhance.Brightness, "sharpness": ImageEnhance.Sharpness}[kind]
	if image.mode != "RGBA":
		return enhancer(image).enhance(factor)
	result = enhancer(image.convert("RGB")).enhance(factor)
	result.putalpha(image.getchannel("A"))
	return result


def convertPicture(source, path, width, quality=90):
	image = loadImage(source)
	if width and width != image.width:
		image = image.resize((width, max(1, round(image.height * width / image.width))), Image.Resampling.BILINEAR)
	saveImage(image, path, quality)


def addPip(basePath, pipPath, osdPath, area, path, quality=90, letterbox=False):
	"""Put the small picture into the screenshot, the OSD stays above it. Without the small picture the screenshot is only converted."""
	image = loadImage(basePath)
	if image.mode != "RGB":
		image = image.convert("RGB")
	if exists(pipPath):
		left, top, width, height = area
		box = (round(left * image.width), round(top * image.height), round((left + width) * image.width), round((top + height) * image.height))
		small = loadImage(pipPath).convert("RGB").resize((max(1, box[2] - box[0]), max(1, box[3] - box[1])), Image.Resampling.BILINEAR)
		if exists(osdPath):
			osd = loadImage(osdPath).convert("RGBA")
			if osd.size != image.size:
				osd = osd.resize(image.size, Image.Resampling.BILINEAR)
			osd = osd.crop((box[0], box[1], box[0] + small.width, box[1] + small.height))
			small.paste(osd, mask=osd.getchannel("A"))
		image.paste(small, box[:2])
	height = image.width * 4 // 5
	if letterbox and image.height < height <= 1080:  # The same as grab does.
		result = Image.new("RGB", (image.width, height))
		result.paste(image, (0, (height - image.height) // 2))
		image = result
	saveImage(image, path, quality)
