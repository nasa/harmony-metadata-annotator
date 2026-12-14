# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v1.11.0] - 2026-12-09

### Changed

- Extends the shift of `XDim` and `YDim` to cell centers (DAS-2563) to 25 more collections:
  - MODIS v7: MYD10A1, MOD10A1F, MOD10C1, MYD10C1, MOD29E1D, MYD29E1D, MYD29P1D and MOD29P1N.
  - VIIRS: VNP10A1, VJ110A1, VJ210A1, VNP10A1F, VJ210A1F, VNP10C1, VJ110C1, VJ210C1, VNP29P1D,
    VJ129P1D, VJ229P1D, VNP30P1D, VJ130P1D, VJ230P1D, VNP30P1N, VJ130P1N and VJ230P1N.

## [v1.10.0] - 2026-11-19

### Added

- Changes `XDim` and `YDim` coordinate variables from upper-left corners to cell centers by shifting them half a pixel, and adds CF bounds variables (`XDim_bnds` and `YDim_bnds`) that hold the pixel edges. This applies only to selected HDF-EOS5 collections whose `XDim` and `YDim` are tagged with `_*shift_to_cell_centers` in the config file.
- Adds support for HDF group exclusion.
- Adds new exclusions that delete the legacy `HDFEOS INFORMATION` group.
- The overrides only target MOD10A1, MOD29P1D, MYD10A1F, MYD29P1N and VJ110A1F collections.

## [v1.9.0] - 2026-11-11

### Added

- Adds overrides for the VIIRS D1F collections (VNP10D1F, VJ110D1F, VJ210D1F) that lack dimension scales.
  The existing `lat` and `lon` variables become dimensions and coordinates variables.

### Changed

- Dimension renaming runs whenever a `dimensions` override applies and a new dim name that matches an existing
  1-D variable in the same group swaps the dimension for that variable.
- The input granule is opened with chunked variables using dask, so the granule is written back chunk by chunk.
- `dask` added to `requirements.txt`.

## [v1.8.1] - 2026-09-23

### Changed

- Restricted the SMAP L3 timestamp `units` metadata overrides in `earthdata_varinfo_config.json`
  so that they no longer apply to the UTC time string variables.

## [v1.8.0] - 2026-08-21

### Changed

- Keep UTC time string variables (matching `time_utc` pattern) for SMAP L3
  collections by removing the SMAP entry from the `ExcludedScienceVariables`
  list in the `earthdata_varinfo_config.json` configuration file. This is the companion to
  the HOSS v1.3.0 change (DAS-2498). With these changes in place, requests for SMAP granules
  can include the UTC time strings and the annotator retains and annotates them instead of
  deleting them from the output.

## [v1.7.1] - 2026-05-14

### Changed

- Updated `get_variables_to_delete()` to utilize the
  `get_excluded_science_variables()` method from `earthdata-varinfo`
  for consistency and commonality.

## [v1.7.0] - 2026-04-14

### Changed

- Metadata Annotator adds and updates history_json attributes to HDF5 and NetCDF4
 output file

## [v1.6.0] - 2025-11-07

### Changed

- Adds ability to create dimensions shared between groups.
- Adds configuration entries to create shared dimensions at the root level for SPL3SMP, SPL3SMP_E,
  SPL3FTA, and SPL3SMA.

## [v1.5.0] - 2025-10-13

### Changed

- Adds ability to exclude variables from the output using earthdata-varinfo configuration.
- Adds configuration entries to exclude SMAP L3 string variables.
- Changes xarray engine from default netcdf4 to h5netcdf.

## [v1.4.0] - 2025-09-30

### Changed

- Updates the units attribute on SMAP L3 timestamp variables to
  `seconds since 2000-01-01 11:58:55.816Z`.

## [vX.Y.Z] - Unreleased

### Changed

- Release notes for the Metadata Annotator will now include the commit history
  for that release.

## [v1.3.0] - 2025-09-16

### Changed

- Changes parameters when opening xarray.datatree so that strings are decoded from characters properly.
- Internally updates xarray and removes h5netcdf dependencies.

## [v1.2.0] - 2025-09-02

### Changed

- Child groups no longer have dimensions propagated down from the parent allowing panoply to plot output fields correctly.

## [v1.1.0] - 2025-08-13

### Changed

- Adds the concept and use of temporary attribute metadata overrides. Temporary attributes can be
  defined in the earthdata-varinfo configuration by using a prefix of `_*` on the attribute name.
  The metadata-annotator makes these attributes accessible in the varinfo object to assist with
  other annotations, but prevents these from being written to the datatree object and netcdf output
  file.
- Updates `master_geotransform`, `corner_point_offsets`, `subset_index_reference` from persistent
  attribute annotations to temporary attributes.
- Add Developer Notes section to README to detail the configuration required for creating spatial
  dimension variables and explain temporary attributes.


## [v1.0.4] - 2025-07-22

### Changed

- Prevent creation of unreferenced grid mapping and dimensions variables.


## [v1.0.3] - 2025-06-25

### Changed

- Add missing fill value attribute to latitude/longitude variables in SPL2SMAP_S, SPL3FTA, SPL3FTP,
  and SPL3FTP_E.
- Remove comma delimiter in coordinates attribute override for SPL3SMP & SPL3SMP_E.


## [v1.0.2] - 2025-06-06

### Changed

- Fixed geotransform metadata on `/EASE2_global_projection_36km`


## [v1.0.1] - 2025-05-28

### Changed

- Update the coordinates attribute metadata override for SPL3SMP and SPL3SMP_E to prevent the
  override on dimension variables. Also, add a metadata override that deletes the coordinate
  attribute on the latitude_pm and longitude_pm variables for SPL3SMP and SPL3SMP_E.

## [v1.0.0] - 2025-05-14

### Changed

- Use the index ranges from the history attribute to calculate the grid start index if configured to do so.
  The dimension scales are then determined based on the projection attributes provided in the associated grid
  mapping variable's `master_geotransform`.
- Update spatial dimension variables with a dimension scale that is computed based off the
  associated grid mapping variable's `master_geotransform` and the determined grid start index.
  Currently, the grid start index can be determined from the dimension's associated row/col index
  variable.
- Update Harmony Metadata Annotator to rename pseudo dimension variables
  that get created in collections that do not have dimension variables.
  Rename the dimension variables with the names provided in the earthdata-varinfo configuration file.
- Update the earthdata varinfo configuration file for SMAP L3 collections to make
  the global grid mapping variables resolution specific, add a `master_geotransform`
  attribute to all grid mapping variables, add missing dimension variables, and create a dimensions
  attribute on their associated variables.

## [v0.0.1] - 2025-03-28

### Added

- This is the first formal release of the Harmony Metadata Annotator as
  as Docker image available through the GitHub Container Registry.
- Service functionality: Ability to create, update, delete metadata attributes
  for a variable as specified via an `earthdata-varinfo` configuration file.
- Initial repository setup with utility scripts and Dockerfiles.

[v1.11.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.11.0
[v1.10.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.10.0
[v1.9.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.9.0
[v1.8.1]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.8.1
[v1.8.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.8.0
[v1.7.1]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.7.1
[v1.7.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.7.0
[v1.6.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.6.0
[v1.5.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.5.0
[v1.4.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.4.0
[v1.3.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.3.0
[v1.2.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.2.0
[v1.1.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.1.0
[v1.0.4]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.0.4
[v1.0.3]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.0.3
[v1.0.2]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.0.2
[v1.0.1]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.0.1
[v1.0.0]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/1.0.0
[v0.0.1]: https://github.com/nasa/harmony-metadata-annotator/releases/tag/0.0.1
