# TakeCut privacy policy

This notice covers the TakeCut 3.1.0 Windows desktop app. You can edit locally without creating a TakeCut account.

## Local editing

In Local mode, TakeCut reads the recordings, Audacity projects and scripts you select. It detects speech, calculates word timings, compares takes and creates separate output files on your PC. Local editing does not send those files to the developer or a cloud speech service.

- TakeCut stores preferences and a history of up to 25 recent exports, including file paths, in the app's local data. Use a separate Windows account if others share your computer and these paths are sensitive.
- If transcript reuse is enabled, TakeCut stores encrypted recognition results, including word timings, protected by your Windows account. When a new cache-enabled recognition run starts, TakeCut removes entries older than seven days and prunes older entries beyond a 32 MB budget. If you stop using the app, those files may remain until you clear them.
- To remove cached results, open **Model settings** and select **Clear saved transcripts**. Switch off **Reuse transcripts** and save your settings to prevent new entries.
- Processing uses temporary files, which TakeCut normally removes when a job ends. A crash can leave files in the Windows temporary folder. After closing TakeCut, check for leftover TakeCut job folders there.
- You control exported audio, Audacity projects, captions and reports. Delete unwanted exports from the folder where you saved them. Clearing saved transcripts does not delete those exports.

## Optional online review

Online review is off by default. If you supply a Google Gemini API key and enable online review, TakeCut can send speech clips, transcript text and script content directly to Google for review. Google also receives the information needed to authenticate and deliver the request. Only enable this feature for material you have permission to share.

TakeCut saves your API key locally using Windows-backed encryption. You can disable online review or remove the stored key in settings. Removing a key or clearing the local cache does not remove data already sent to Google. Google's handling of requests depends on your account and service terms. See the [Gemini API terms](https://ai.google.dev/gemini-api/terms) and [Google Privacy Policy](https://policies.google.com/privacy).

## Support

For questions about how TakeCut handles files, use the [TakeCut support page](https://github.com/Alamofficial/Takecut/issues). Issues are public. Do not post recordings, scripts, transcripts, API keys, identity documents or screenshots containing personal information.
