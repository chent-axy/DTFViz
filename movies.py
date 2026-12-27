"""Render a local projection of a normal mode, retaining exact 3-D bond distances."""
from base64 import b64encode
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from ase.geometry import find_mic
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg
import numpy as np


def projection(points, vectors):
    """Choose an orthographic view with visible motion and little atom overlap."""
    best = -np.inf
    pairs = np.triu_indices(len(points), 1)
    for angle in np.linspace(0, np.pi * 2, 32, endpoint=False):
        for tilt in (0.35, 0.7, 1.05):
            horizontal = np.array([np.cos(angle), np.sin(angle), 0])
            up = np.array([-np.sin(angle)*np.sin(tilt), np.cos(angle)*np.sin(tilt), np.cos(tilt)])
            basis = np.stack([horizontal, -up], axis=1)
            xy = points @ basis
            separation = np.linalg.norm(xy[pairs[0]]-xy[pairs[1]], axis=1)
            score = np.linalg.norm(vectors @ basis) - np.maximum(0.85-separation, 0).sum()
            if score > best:
                best, result = score, basis
    return result


def render_frames(mode, frame, settings, symbols, styles):
    sites = sorted(set(np.flatnonzero(np.linalg.norm(mode["vectors"], axis=1) > 0))
                   | {i for pair in mode["pairs"] for i in pair})
    names = [symbols[i]+str(i+1) for i in sites]
    coords = np.asarray(frame["positions"])[sites]
    vectors = np.asarray(mode["vectors"])[sites]
    pairs = [(sites.index(i), sites.index(j)) for i, j in mode["pairs"]]
    bonds = [(sites.index(i), sites.index(j)) for i, j, *tail in frame["bonds"]
             if not tail and i in sites and j in sites]
    basis = projection(coords, vectors)
    xy = coords @ basis
    margin = settings["amplitude"] + 0.4
    scale = min(np.array([650, 410])/(np.ptp(xy, axis=0)+2*margin))
    center = (xy.min(axis=0)+xy.max(axis=0))/2
    font_path = Path("C:/Windows/Fonts/arial.ttf")

    def font(size):
        return ImageFont.truetype(str(font_path), size) if font_path.exists() else ImageFont.load_default(size)

    title, body, small = font(29), font(21), font(17)
    cell = np.array(frame["cell"]) / np.array(settings["repeat"])[:, None]
    for step in range(settings["frames"]):
        amplitude = settings["amplitude"] * np.sin(2*np.pi*step/settings["frames"])
        points = coords + amplitude*vectors
        screen = (points @ basis - center)*scale + [366, 347]
        image = Image.new("RGB", (1024, 640), "#f5f7fc")
        draw = ImageDraw.Draw(image)
        draw.text((32, 24), f"{mode['state']}   /   Mode {mode['number']}     {mode['frequency']:.3f}i cm^-1",
                  font=title, fill="#22324d")
        draw.text((32, 66), "Local normal mode    ·    projected displacement", font=small, fill="#556785")
        draw.rounded_rectangle((716, 112, 1002, 565), 16, fill="white")
        draw.text((738, 135), "Distance (Å)", font=body, fill="#303e58")
        for i, j in bonds:
            draw.line([tuple(screen[i]),tuple(screen[j])], fill="#a5b3c8", width=8)
        for k, (i, j) in enumerate(pairs):
            color = ["#5148cc", "#07857e", "#c5551d", "#3579c4"][k % 4]
            draw.line([tuple(screen[i]),tuple(screen[j])], fill=color, width=4)
            length = float(find_mic(points[j]-points[i], cell, frame["pbc"])[1])
            draw.text((738, 188+62*k), f"{names[i]}–{names[j]}", fill=color, font=body)
            draw.text((980, 188+62*k), f"{length:.4f}", fill=color, font=body, anchor="ra")
        for i, (x,y) in enumerate(screen):
            symbol = symbols[sites[i]]
            r = {"H":15, "O":21}.get(symbol, 26)
            draw.ellipse((x-r,y-r,x+r,y+r),fill=styles[symbol]["color"],outline="#71839a",width=2)
            draw.text((x,y),names[i],font=small,anchor="mm",fill="#23324c" if symbol=="H" else "white")
        for (x,y), (dx,dy) in zip(screen, vectors @ basis):
            length = np.hypot(dx,dy)
            if length < 0.12:
                continue
            unit = np.array([dx,dy])/length
            end = np.array([x,y])+unit*(23+45*length)
            side = np.array([-unit[1],unit[0]])*5
            draw.line([tuple(np.array([x,y])+unit*20),tuple(end)],fill="#182b48",width=3)
            draw.polygon([tuple(end),tuple(end-unit*11+side),tuple(end-unit*11-side)],fill="#182b48")
        draw.text((738, 490), f"Peak    {settings['amplitude']:.3f} Å",font=small,fill="#556785")
        draw.text((738, 519), f"Frame  {step+1} / {settings['frames']}",font=small,fill="#556785")
        draw.line((32,600,992,600),fill="#dce2f0",width=6)
        draw.line((32,600,32+960*(step+1)/settings["frames"],600),fill="#5148cc",width=6)
        yield image


def encode(mode, frame, settings, symbols, styles):
    fps = settings["fps"]
    images = []
    with TemporaryDirectory() as folder:
        output = Path(folder)/"motion.mp4"
        writer = imageio_ffmpeg.write_frames(str(output), (1024, 640), fps=fps, codec="libx264",
                                             quality=8, output_params=["-threads", "2", "-movflags", "+faststart"])
        writer.send(None)
        try:
            for image in render_frames(mode, frame, settings, symbols, styles):
                writer.send(image.tobytes())
                images.append(image.quantize(colors=128))
        finally:
            writer.close()
        gif = BytesIO()
        images[0].save(gif, format="GIF", save_all=True, append_images=images[1:],
                       duration=round(1000/fps), loop=0, optimize=False)
        return {"gif": b64encode(gif.getvalue()).decode("ascii"),
                "mp4": b64encode(output.read_bytes()).decode("ascii")}
