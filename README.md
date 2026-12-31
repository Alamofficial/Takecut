# TakeCut 3.1.0

A local-first Windows x64 editor for Hindi and Hinglish narration. Compare nearby performances, match speech to a script and review suggested cuts before exporting a separate clean Audacity project. Developed from the existing TakeCut 2 project.

## Changes in 3.1.0

- Script matching now checks for a complete reading after multiple false starts. It also handles restarts that span several pauses and trims repeated sentence endings near quiet boundaries.
- Fast and Balanced modes batch speech recognition. Precise keeps sequential decoding. Repeated edits can reuse encrypted word timings on the same Windows account.
- The header displays the installed version. Recognition shows when local Whisper Large v3 files are present.

## Get started

Extract the complete Windows ZIP, then run TakeCut.exe. The portable app is unsigned. The GitHub source ZIP is for building, and has no model weights or runtime.

1. Save and close your Audacity 3 project. Drop the AUP3 or a standalone recording into Studio. Common inputs include WAV, MP3, FLAC, M4A and OGG. Use one narrator and no music where possible.
2. Add the actual narration script as a DOCX or TXT, with spoken lines in order. Exclude directions and headings. Roman Hindi and Devanagari are supported. The script guides decisions and does not replace audio or invent missing words.
3. Choose a recognition engine. Leave Review before export enabled and try the 150 ms pause setting. Tune to taste.
4. Click Analyze takes. Listen to flagged clips, compare repeats, and change Keep or Remove. Use All to see every detected speech region. Keyboard shortcuts are Space, arrow keys, K and R. Review is at the whole-take level. To avoid within-take repeat trimming, turn off Short repeats in settings. This does not disable the existing cross-take overlap checks.
5. Export clean copy. You get a new numbered AUP3 plus selected WAV, CSV and SRT sidecars. Open the result in Audacity to verify it. SRT is a rough transcript of retained words on the new timeline. Correct names and timings before publishing.

## Speed and repeat edits

Balanced is the default. It groups nearby speech into chunks of up to 28 seconds, shortens long pauses for recognition only, and searches two candidate paths. Fast uses one path. Precise uses the original sequential decoder and up to five paths. The Small Fast engine always uses one path. Continuous speech over 28 seconds uses the sliding-window decoder to avoid truncation. Check uncertain words and retakes in Review, especially in Fast mode.

Model settings controls batch size. Auto uses up to two chunks on CPU and four on NVIDIA CUDA. Low available memory or a failed batch can reduce this. Larger batches can increase latency on some CPUs. The progress indicator shows completed chunks, reused chunks and estimated remaining recognition time.

Reuse transcripts is enabled by default on Windows. TakeCut saves per-chunk words, confidence and timings under %LOCALAPPDATA%/TakeCut/speech-cache-v1 with Windows user encryption. It uses hashes of audio, timing boundaries, model metadata, decoding settings and hints to identify matches. It still checks your current script and recomputes edits. At the start of each cache-enabled recognition run, entries older than seven days and entries beyond the newest 32 MB are pruned. To remove these files immediately use Model settings → Clear saved transcripts. Disable Reuse transcripts and save settings to prevent future caching.

## Recognition modes

- **Whisper Small** is bundled and works offline. It supplies timestamped speech, assisted by a short list of possible names from the script. Fast uses a smaller search.
- **Accuracy+** uses Whisper word timing and an optional second transcription for difficult takes from [Trelis Tara](https://huggingface.co/Trelis/tara) in mixed Hindi-English mode. It can flag conflicts for listening. Under Model settings choose Install Tara to download model files (about 3.09 GB) and a local inference runtime. This needs internet, 10 GB free and significant RAM. CPU inference may be slow. Close and reopen the app if setup was interrupted. No audio is sent to Tara's model host.
- **Whisper Large v3** accepts an existing local CTranslate2 Whisper model. Choose Large v3 folder, then put model.bin, config.json, tokenizer.json, vocabulary and the required model metadata directly in that directory. It is not included.
- TinyASR is not used. The legacy Vosk engine is retained for compatibility with the v2 regression tests.
- Speech detection can use DirectML, with an automatic CPU fallback. NVIDIA acceleration for recognition is separate and needs compatible CUDA libraries. CPU is the default. Room-noise reduction is conservative and optional. Avoid stacking multiple noise filters.

## Accuracy and safety

The raw project is read without writing to it. The new AUP3 contains one merged mono or stereo track. It is not a full duplicate of the original project structure. The writer uses an Audacity 3.7.9 layout. AUP4 is not supported. Render envelopes, effects, time stretching and pitch shifts before use. Mute other speakers and BGM. Complex automation and history are omitted.

The app compares the script in order, the transcript, sound and nearby takes. It can still miss a quiet word, choose the wrong performance or retain a cough. Do not rely on it to remove noise that overlaps speech. Review uncertain takes and listen to final joins. Review playback is mono at 16 kHz, capped at two minutes per take. The exported audio uses the input sample rate. Long recordings can require several GB of temporary disk space. WAV export is limited to 4 GB.

## Privacy

Local mode is the default. The optional online review in Settings sends speech clips, transcript and script to Google Gemini under your own API key. Do not enable it for private work unless permitted. Settings and export history are stored in Electron user data. Temporary voice data is removed on normal job completion. After a crash inspect the Windows temporary folder for leftover TakeCut directories. Optional models live under LocalAppData/TakeCut.

## Build from source

On Windows x64 install Python 3.14 with pip and the .NET Framework compiler. Run the commands below from the repository root. The build also fetches an isolated Python 3.12 runtime for decoding and Whisper. A manual GitHub Actions workflow is included.

~~~powershell
python scripts/build.py
python scripts/test.py
python scripts/build.py --zip
~~~

Attach the built Windows ZIP to a release. Keep runtime binaries, model downloads, real recordings, credentials and local settings out of Git history. Review the licenses and notices for bundled dependencies and choose your own project license before publication. The public CI build and optional Tara setup have not been independently verified.
