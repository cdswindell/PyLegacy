# Release decisions awaiting core review

The user requested review of PyLegacy PR #27 before the PyCab-Qt code is pushed.
The public PyCab-Qt repository has been created, but no extraction code is pushed.
No master merge, release tag, PyPI publication, or Flatpak release is authorized
by completing this review checkpoint.

The user is considering PyTrain 3.0.0 and starting PyCab-Qt at 3.0.0 as well.
Actual release versions remain undecided. The local 2.16.8 core / 0.1.0 GUI build
versions are prospective validation fixtures, not selected release versions.

After review, reconcile GUI core-dependency bounds, independent GUI SCM tags,
prospective CI/development build versions, documentation, and Flatpak locks with
the chosen versions. Keep the bundle version greater than the installed v2.16.7.

Before tagging the core migration release, configure trusted publishing for
pytrain-ogr-nogpio and merge the Flatpak release gate. Configure both GUI PyPI
projects and complete platform acceptance before enabling automatic publication.

PyCab-Qt push gate: PR #27 must be merged and the first new PyTrain package
builds from that merge must be complete. PR acceptance alone does not lift the hold.
