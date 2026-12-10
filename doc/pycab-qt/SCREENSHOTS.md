# Qt manual screenshot reference

Refreshed December 9, 2026. The [user manual](README.md) pairs the approved Raspberry Pi layout with the Steam Deck's two-pane interface.

| Profile | Captured window | Presentation |
| --- | --- | --- |
| Raspberry Pi | 720 × 1280 | Portrait cab, inline roster search/sort, original control placement |
| Steam Deck | 1280 × 800 | Complete landscape window, two independent panes, pane-local editors below the emergency headers |

These are Qt window captures of the current application components with sample records. The capture run copies the checkout's QML and substitutes Linux platform checks in that temporary copy to show the Pi/Deck touch keyboards and hide Mac-only preview controls. It uses the production controllers and Basic Qt style with an offscreen software renderer. The repository's production QML is not modified for capture.

Each scene starts in a separate process with isolated preferences and working/cache directories. CommandReq and PdiReq delivery, controller input startup, and saved-engine writes are intercepted. The capture rejects attempted command sends. LCS inventory is populated from sample received packets; no listener, PyTrain server, locomotive, or LCS board is used.

The conflict images preserve a local Switch draft and introduce a separate received identity change. The red field, unchanged number field, Reload/Keep Editing actions, and disabled Save/Clear are the real editor presentation. The Hold image supplies the production local momentary-preview state without energizing an output. Help images use the bundled resolved controller profile.

The refresh checks the PNG dimensions, relative image/link targets, and selected pages visually. Fonts, physical touch precision, perceived haptic strength, controller numbering, Gamescope, and the installed Flatpak still need physical-device checks. See the [controller test plan](STEAM_DECK_CONTROLLER_TEST_PLAN.md). The dated handoff records implementation and test history; screenshots do not establish hardware acceptance.

Temporary capture scripts, logs, and review contact sheets stay outside the implementation commit. Keep the manual's screenshot names stable when refreshing an existing scene, and add a descriptive new name when a distinct state needs its own example.
