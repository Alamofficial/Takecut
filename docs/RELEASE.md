# Release checklist

1. Build with the manual Windows workflow or follow README.md. Keep the same Inno Setup AppId for upgrades. Package the entire dist/TakeCut directory.
2. Check both bundled models and test retakes with a consented sample. Verify the clean project in Audacity.
3. Test the Setup EXE on a fresh Windows account. Check the Desktop and Start menu shortcuts, then uninstall through Settings and confirm that user files remain.
4. Review model licenses and attribution. Publish the Setup EXE as the primary download, retain the optional portable ZIP, and publish their SHA-256 checksums. Keep the binaries out of Git.
