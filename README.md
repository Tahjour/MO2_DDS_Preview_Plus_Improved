# DDS Preview Plus Improved

Built for this Skyrim Special Edition setup with MO2 2.5.2 x64, Qt 6.7.1, PyQt6 and Preview NIF 0.6.0. The existing DDS decoder in plugins/data/DDS is required.

## Using the preview

- Select a loose DDS in Information → Filetree or the File Explorer plugin. Open Full Preview keeps the physical copy. Double-click in Filetree still opens MO2’s preview.
- Select a source above each pane. Split Preview appears when there are multiple sources. Use the wheel to zoom, right or middle drag to pan, and double-click to reset. Sync Cameras links the two views.
- The mesh list is keyed to the virtual texture path. Both sides can list the same meshes while rendering different texture copies. Winning files checks which actual mesh wins, including when a replacement no longer uses this DDS. All files includes overwritten and indexed hidden loose copies from the enabled profile. Individual mods filter the matching copies.
- Select a mesh and use Preview Mesh or double-click its row. Selected DDS and Winning DDS affect only that texture in the separate Preview NIF window. If the source cannot be verified, the viewer reports this. The native preview still has its own texture controls.
- Hide Other Copies only renames eligible loose copies after confirmation. Unhide restores matching hidden copies if destinations are clear. Packed data and game files stay read-only. The original Manage Files dialog is separate.

## Index

The first preview starts the background scan. Cached archive directories and reverse references live under the Qt generic cache folder in MO2-DDS-Plus. The first scan can take minutes on a large profile. Rows marked Checking are provisional. Refresh after changing files outside MO2. The cache checks timestamps and sizes, and re-evaluates winners without reparsing unchanged meshes.

Archive ordering follows the supplied Skyrim SE NIF preview source. Profile and vanilla INI archives load first, then each enabled plugin’s matching BSA and its “ - Textures.bsa” in load order. The Python reader supports BSA 104/105. Only direct DDS path strings embedded in NIFs are indexed. Runtime texture swaps, generated paths, external material references and texture sets supplied only through plugin records may differ in game.

## Files and rollback

Stage changes here first. Copy DDSPreview.py, dds_sources.py, dds_archive.py, ModFilesTab/__init__.py and the dds_plus package into the corresponding MO2 plugins paths. Keep the rest of ModFilesTab intact. The native helper uses the already loaded Preview NIF plugin. The included sqlite3.dll is a fallback for MO2’s embedded Python. UMP is left installed.

To roll back, exit MO2, restore the four original files from backups/20261217-before-plus to their matching paths under the MO2 plugins directory, and move the new dds_plus folder outside plugins. The cache can remain in place. No profile edits are needed.

## Development checks

Run Python 3.12 with -m unittest discover tests. Run tests/qt_check.py with the supplied NIF source ZIP path as the argument on this Windows setup. The Qt harness uses real MO2 Qt DLLs, temporary fixtures and a simulated organizer. Its selector test uses a simulated NIF tree.

Use build_bridge.cmd with Visual Studio 18 Community, Qt 6.7.1 MSVC x64 headers and import libraries, and the MO2 uibase v2.5.2 source tree in .build. The helper uses the public MOBase::IPluginPreview interface. Rebuild and retest for other MO2 or Qt versions.
