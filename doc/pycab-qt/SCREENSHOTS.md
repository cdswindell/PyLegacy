# Qt manual screenshot reference

Baseline refreshed December 9, 2026 from **`ee421f25a`** on `qt-ui-rearchitecture`. Selected captures were updated December 10 with the source changes in this revision: Pi controls and Add Accessory; the Deck name keyboard; Crew/Tower/lighting dialogs; Pi/Deck state-value sliders; and the Train 20/53 Active Cars example. The [user manual](README.md) pairs the approved Raspberry Pi layout with the Steam Deck's two-pane interface.

| Profile | Captured window | Presentation |
| --- | --- | --- |
| Raspberry Pi | 720 × 1280 | Portrait cab, inline roster search/sort, original control placement |
| Steam Deck | 1280 × 800 | Complete landscape window, two independent panes, pane-local editors below the emergency headers |

These are Qt window captures of the current application components with sample records. The capture run copies the checkout's QML and substitutes Linux platform checks in that temporary copy to show the Pi/Deck touch keyboards and hide Mac-only preview controls. It uses the production controllers and Basic Qt style with an offscreen software renderer. The repository's production QML is not modified for capture.

Each scene starts in a separate process with isolated preferences and working/cache directories. CommandReq and PdiReq delivery, controller input startup, and saved-engine writes are intercepted. The capture rejects attempted command sends. LCS inventory is populated from sample received packets; no listener, PyTrain server, locomotive, or LCS board is used.

The conflict images preserve a local Switch draft and introduce a separate received identity change. The red field, unchanged number field, Reload/Keep Editing actions, and disabled Save/Clear are the real editor presentation. The Hold image supplies the production local momentary-preview state without energizing an output. Help images use the bundled resolved controller profile. The fitting/overflowing roster comparison uses a short Train list beside a populated Engine list. The Train Info example uses a populated consist. The new Info examples show full-width Deck fields and retained tab/image alignment. Keyboard and value-editor examples show the actual fixed headers and footer actions; / and , are visible beside Space on the keyboard.

Relative controls are captured at rest; their tap/hold, trough, cancellation, silent release, and joystick-ownership behavior is described from the implementation and native regression coverage, not inferred from a still image. Headless captures do not start haptic output, and screenshots cannot establish click intensity, the 20-per-second limiter in use, or perceptual separation of requested levels.

The refresh checks the PNG dimensions, relative image/link targets, and selected pages visually. Fonts, physical touch precision, perceived haptic strength, controller numbering, Gamescope, and the installed Flatpak still need physical-device checks. See the [controller test plan](STEAM_DECK_CONTROLLER_TEST_PLAN.md). The dated handoff records implementation and test history; screenshots do not establish hardware acceptance.

The Pi Add Accessory layout no longer measures its own resized fields when computing expanded height. Its December 10 capture is warning-free; the native Add/Info regression rejects binding-loop, TypeError, and ReferenceError diagnostics while checking field and footer geometry.

The new state-slider captures show absolute draft controls using the cab's trough and value grip. Pointer/native controller tests establish discrete feedback, retained release values, Set/Cancel semantics, and pane ownership; a still image cannot establish physical haptic response. The full Deck Crew/Tower examples fit their choices without overflow at 1280 × 800. The constrained native layout scenarios separately exercise scrollbar gutters and the directional hints.

Temporary capture scripts, logs, and review contact sheets stay outside the implementation commit. Keep the manual's screenshot names stable when refreshing an existing scene, and add a descriptive new name when a distinct state needs its own example.


The December 10 Active Cars examples select Train 20, then Train 53, then Train 20 again. The car belongs to Train 20 and the purple tile represents the other active train, Train 53. The same source filters trains out of Engine scope; native tests cover switching back and forth and empty-car lists. Shutdown eligibility is captured on the background snapshot worker and verified with TMCC and Legacy shutdown states.
