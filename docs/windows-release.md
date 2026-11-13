# Windows installer releases

The `Windows installer release` workflow runs when a version tag such as
`v1.0.0` is pushed to this repository. It builds the installer from the tagged
BE source and the FE source selected by the `JSM_FE_REF` repository variable
(default: `main`), then creates a draft GitHub Release in `jsm-be` with
`JSM-Setup.exe`. The draft stays unpublished until a maintainer reviews and
publishes it.

Before tagging, merge the Windows packaging support into the BE default branch
and make sure the selected FE ref includes local desktop support. If the FE
repository is private, configure the `JSM_FE_READ_TOKEN` secret with read access;
`JSM_FE_REPOSITORY` can override the default `HyperDataLab/jsm-fe` repository.
The tag must match `ProductVersion` in `installer.iss`. No snapshot is passed to
the build, so the installer starts with an empty local journal database.

To publish a new draft after the workflow is merged:

```powershell
git tag v1.0.0
git push origin v1.0.0
```
