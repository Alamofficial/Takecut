"""Stage the complete export and commit without replacing an existing file on Windows."""

import csv
import shutil
import uuid
import wave
from pathlib import Path

import numpy as np
from aup import check, project_file


def wav(path, data, rate):
    with wave.open(str(path), "wb") as w:
        w.setparams((data.shape[1], 2, rate, len(data), "NONE", "NONE"))
        for i in range(0, len(data), 262144):
            w.writeframesraw(
                np.rint(np.clip(data[i : i + 262144], -1, 1) * 32767)
                .astype("<i2")
                .tobytes()
            )


def report(path, cuts, rate):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "take",
                "source_in_s",
                "source_out_s",
                "output_in_s",
                "output_out_s",
                "padding_s",
            ]
        )
        pos = 0
        for i, a, b, pad in cuts:
            end = pos + round(b * rate) - round(a * rate)
            writer.writerow(
                [
                    i + 1,
                    round(a, 4),
                    round(b, 4),
                    round(pos / rate, 4),
                    round(end / rate, 4),
                    round(pad, 4),
                ]
            )
            pos = end + round(pad * rate)


def subtitles(path,cuts,rate,rows,segments):
    def stamp(s):
        m=round(1000*s)
        return f"{m//3600000:02}:{m//60000%60:02}:{m//1000%60:02},{m%1000:03}"
    position=0;lines=[];group=[];last=0
    def flush():
        if group:
            lines.append(str(len(lines)+1)+'\n'+stamp(group[0][0])+' --> '+stamp(group[-1][1])+'\n'+' '.join(x[2] for x in group)+'\n')
            group.clear()
    for i,a,b,pad in cuts:
        for w in rows[i]:
            x=segments[i][0]+w['start'];y=segments[i][0]+w['end']
            if not a<=(x+y)/2<b:continue
            l=max(last,position/rate+max(0,x-a));r=position/rate+min(b-a,y-a)
            if r-l<.01:continue
            if group and (r-group[0][0]>4.8 or l-last>.45 or len(group)>=12):flush()
            group.append((l,r,w['word']));last=r
        position+=round(b*rate)-round(a*rate)+round(pad*rate)
    flush()
    path.write_text('\n'.join(lines),'utf-8-sig')

def save(source, config, z, rate, cuts, status, tmp):
    target = Path(config.get("folder") or source.parent)
    check(target.is_dir(), "Choose an available output folder.")
    check(
        shutil.disk_usage(target).free
        > z.nbytes * (1.55 if config.get("wav") else 1.05) + 50000000,
        "Free more space in your output folder.",
    )
    if config.get("normalize"):
        status(89, "Setting peak level to −1 dBFS")
        peak = max(np.max(np.abs(z[i : i + 262144])) for i in range(0, len(z), 262144))
        if peak > 0.0001:
            for i in range(0, len(z), 262144):
                z[i : i + 262144] *= 10 ** (-1 / 20) / peak
        if isinstance(z, np.memmap):
            z.flush()
    # A short preview is held by the desktop app only until the next edit.
    wav(tmp / "preview.wav", z[: rate * 30], rate)
    base = target / (".takecut-" + uuid.uuid4().hex)
    staged = {}

    def stage(ext):
        staged[ext] = Path(str(base) + ext + ".tmp")
        return staged[ext]

    try:
        if config.get("wav"):
            check(
                z.nbytes // 2 < 4294967200,
                "WAV would exceed 4 GB. Turn off WAV export.",
            )
            status(90, "Saving the WAV copy")
            wav(stage(".wav"), z, rate)
        if config.get("report"):
            report(stage(".csv"), cuts, rate)
        if config.get('_captions'):
            subtitles(stage('.srt'),cuts,rate,*config['_captions'])
        project_file(
            stage(".aup3"),
            z,
            rate,
            lambda f: status(
                91 + 8.8 * f,
                "Saving the Audacity project"
                if f < 0.83
                else "Verifying saved audio blocks",
            ),
        )
        status(99.9, "Finishing export")
        for number in range(1, 10000):
            name = (
                source.stem
                + " - Clean"
                + ("" if number == 1 else " (" + str(number) + ")")
            )
            if any(
                (target / (name + ext)).exists()
                for ext in [".aup3", ".aup3-wal", ".aup3-shm", ".csv", ".wav",".srt"]
            ):
                continue
            done = []
            try:
                for ext, p in staged.items():
                    dest = target / (name + ext)
                    p.rename(dest)
                    done.append(dest)
                return str(done[-1])
            except OSError:
                for dest in done:
                    dest.unlink(missing_ok=True)
                raise
        raise ValueError("Rename this project and try again.")
    finally:
        for p in staged.values():
            p.unlink(missing_ok=True)
            Path(str(p) + "-journal").unlink(missing_ok=True)


def removed_preview(tmp, x, segments, cuts):
    """A short listening reel of entire omitted takes, excluding silence between takes."""
    used = {i for i, *_ in cuts}
    room = 30 * 16000
    chunks = []
    for i, (a, b) in enumerate(segments):
        if i in used:
            continue
        lo = round(a * 16000)
        take = x[lo : min(round(b * 16000), lo + room)].copy()
        if len(take) < 320:
            break
        fade = np.linspace(0, 1, 160)
        take[:160] *= fade
        take[-160:] *= fade[::-1]
        chunks.append(take)
        room -= len(take)
        if room < 3200:
            break
        room -= 2400
        chunks.append(np.zeros(2400, "f"))
    if chunks:
        wav(tmp / "removed.wav", np.concatenate(chunks)[:, None], 16000)
