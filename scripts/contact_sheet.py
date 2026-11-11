"""Make a labelled frame strip (contact sheet) from a run's final.mp4 for reports."""
import subprocess
import sys
from pathlib import Path


def contact_sheet(mp4: Path, out_png: Path, n: int = 6, width: int = 320) -> Path:
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                "csv=p=0", str(mp4)], capture_output=True, text=True).stdout.strip())
    fps_expr = f"fps={n / dur:.5f}"
    vf = (f"{fps_expr},scale={width}:-1,drawtext=text='t=%{{pts\\:hms}}':x=6:y=6:fontsize=16:"
          f"fontcolor=white:box=1:boxcolor=black@0.5,tile={n}x1")
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-vf", vf, "-frames:v", "1", str(out_png)],
                       capture_output=True, text=True)
    if p.returncode != 0:  # drawtext may be unavailable: retry without labels
        vf = f"{fps_expr},scale={width}:-1,tile={n}x1"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-vf", vf, "-frames:v", "1", str(out_png)],
                       check=True)
    return out_png


if __name__ == "__main__":
    print(contact_sheet(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 6))
