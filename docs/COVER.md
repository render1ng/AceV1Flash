# Make a cover

English · [简体中文](i18n/zh/docs/COVER.md) · [日本語](i18n/ja/docs/COVER.md) · [한국어](i18n/ko/docs/COVER.md)

A cover keeps a song's melody and chords and changes everything else: style, instruments, voice, lyrics. The model plans the new song from your description, then follows a musical score you give it instead of writing its own, and writes the music from there. The score's tempo, key and metre go into the plan.

**On the page**: upload the song with **Upload audio** in the library (or pick a song you made), open it and press **Cover**. An uploaded song takes its title, lyrics and description (comment) from the file's tags when it has them; otherwise they stay empty, and you can write them in the song view. The first time, the page shows how to install SheetSage2 (below) and asks for its folder; **Check** runs it once to confirm. SheetSage2 then turns the song into a score, which is kept with the song and opens in the score panel, where you can play and edit it. A song this model made with a score uses its own. Then drag the song from the library onto **Reference song** in Create (its lyrics fill an empty lyrics field), write a description, and press **Generate**: the cover follows the score and is as long as the song.

The rest of this section does the same from the command line.

**1. Install SheetSage2 and turn the song into a score.** [SheetSage2](https://huggingface.co/m-a-p/SheetSage2) is downloaded and run by you; this repository does not include it. It needs access to its repository and to its [MERT-v2-FullSong](https://huggingface.co/m-a-p/MERT-v2-FullSong) encoder on Hugging Face (about 2.7 GB together), Python 3.10 or 3.11 and FFmpeg. Its weights are CC BY-NC 4.0 (non-commercial). Keep it in a folder of its own, laid out as the page expects:

```sh
mkdir sheetsage2 && cd sheetsage2
hf download m-a-p/SheetSage2 --local-dir SheetSage2
hf download m-a-p/MERT-v2-FullSong --local-dir MERT-v2-FullSong
python3.11 -m venv .venv
.venv/bin/pip install torch==2.8.0 torchaudio==2.8.0 -r SheetSage2/requirements.txt
.venv/bin/python SheetSage2/infer.py song.mp3 --output cover-score
```

On Windows the same steps are `py -3.11 -m venv .venv`, `.venv\Scripts\pip install ...` and `.venv\Scripts\python SheetSage2\infer.py ...`.

The service runs SheetSage2 in that environment, one process per song (`acemusic/cover/sheetsage2_runner.py`), so its dependencies never mix with this package's. On a GPU it needs memory beside the music models: about 6 GB peak on an H100 by SheetSage2's own measurement.

On NVIDIA, install PyTorch from its CUDA index as the SheetSage2 card shows. On a Mac, PyTorch from PyPI works and `--device mps` uses the GPU: on an M5 Max a 60-second song took 9 to 11 s on Metal and 23 s on the CPU, after 3 to 23 s of loading, and both gave the same score (FFmpeg 7.0 from Homebrew).

Full mode, as above, writes the score layout the model was trained on: a vocal and an instrumental voice, with chord names. Transcribing a song this model made gave back its own score in 30 of 31 vocal bars. `--melody-only` leaves the chords out, which gives the accompaniment more freedom. Listen to the song while you look over the score: transcription mistakes carry into the cover.

**2. Generate the cover** from `cover-score/score.abc`:

```sh
acemusic run "Acoustic folk, fingerpicked guitar, soft female vocal" \
  --score cover-score/score.abc --duration 185 --lyrics-file lyrics.txt -o cover.flac
```

`acemusic run "…" --cover song.mp3` does both steps at once: it uploads the song, has SheetSage2 transcribe it (after `acemusic sheetsage2 FOLDER` has set it up), and makes the cover as long as the original.

Give `--duration` the length of the original song. A cover made this way and transcribed again kept the vocal pitches in 30 of 31 bars and the chords in all of them. On the page, an imported or edited score can also start a cover: **Generate audio from this musical score** then makes a new song from the form. Over HTTP, `POST /api/library/upload` takes an audio file as the body and adds it to the library, `POST /api/sessions/{id}/score` returns a song's score (transcribing it with SheetSage2 when it has none), and that ABC goes as `score` with the other fields of `/api/sessions`.
