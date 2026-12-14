"""Tests for metadata_annotator.annotate.py."""

from os.path import join as path_join
from os.path import split as path_split
from unittest.mock import patch

import numpy as np
import pytest
import xarray as xr
from freezegun import freeze_time
from varinfo import VarInfoFromNetCDF4

from metadata_annotator.annotate import (
    annotate_granule,
    construct_dim_path,
    copy_shared_dimensions_to_parent,
    create_new_variable,
    delete_item,
    ensure_dimension_node_exists,
    get_dimension_variables,
    get_excluded_items,
    get_geotransform_config,
    get_grid_start_index,
    get_matching_groups_and_variables,
    get_new_dimension_variables,
    get_referenced_variables,
    get_spatial_dimension_type,
    get_spatial_dimension_variables,
    get_start_index_from_row_col_variable,
    has_dimension_override,
    is_exact_path,
    is_temporary_attribute,
    shift_to_cell_centers,
    update_dimension_names,
    update_dimension_variables,
    update_group_and_variable_attributes,
    update_metadata_attributes,
    update_spatial_dimension_values,
)
from metadata_annotator.exceptions import (
    AmbiguousDimensionVariables,
    InvalidDimensionAttribute,
    InvalidDimensionsConfiguration,
    InvalidGridMappingReference,
    InvalidSubsetIndexShape,
    IrregularCoordinateSpacing,
    MissingDimensionAttribute,
    MissingStartIndexConfiguration,
    MissingSubsetIndexReference,
)

MOD29P1D_GRID_PATH = '/HDFEOS/GRIDS/MOD_Grid_Seaice_1km'

# MODIS and VIIRS collections with XDim and YDim pointing to upper-left pixel corners.
CELL_CENTER_SHIFT_COLLECTIONS = [
    'MOD10A1',
    'MYD10A1',
    'MOD10A1F',
    'MYD10A1F',
    'MOD10C1',
    'MYD10C1',
    'MOD29E1D',
    'MYD29E1D',
    'MOD29P1D',
    'MYD29P1D',
    'MOD29P1N',
    'MYD29P1N',
    'VNP10A1',
    'VJ110A1',
    'VJ210A1',
    'VNP10A1F',
    'VJ110A1F',
    'VJ210A1F',
    'VNP10C1',
    'VJ110C1',
    'VJ210C1',
    'VNP29P1D',
    'VJ129P1D',
    'VJ229P1D',
    'VNP30P1D',
    'VJ130P1D',
    'VJ230P1D',
    'VNP30P1N',
    'VJ130P1N',
    'VJ230P1N',
]

# The VIIRS D1F collections only need the dimension scales fix.
CELL_CENTER_CONFIGURATION_CASES = [
    (short_name, True) for short_name in CELL_CENTER_SHIFT_COLLECTIONS
] + [(short_name, False) for short_name in ['VNP10D1F', 'VJ110D1F', 'VJ210D1F']]


def test_is_exact_path_is_exact():
    """Returns True when the input is a path with no regular expression syntax."""
    assert is_exact_path('/path/one')


def test_is_exact_path_wild_card():
    """Returns False when the input has '.*' to match multiple characters."""
    assert not is_exact_path('/path/.*')


def test_is_exact_path_alternates():
    """Returns False when the input has '(one|two)', indicating alternates."""
    assert not is_exact_path('/(path_one|path_two)/variable')


def test_update_metadata_attributes_variable(sample_netcdf4_file, sample_varinfo):
    """Check that attributes are added and updated."""
    with xr.open_datatree(sample_netcdf4_file, decode_times=False) as test_datatree:
        # First call the function under test:
        update_metadata_attributes(test_datatree, '/variable_one', sample_varinfo)

        # Check outputs from the function:
        assert set(test_datatree['/variable_one'].attrs.keys()) == set(
            ['coordinates', 'grid_mapping', 'units']
        )

        # The units had no overrides, so should be unchanged.
        assert (
            test_datatree['/variable_one'].attrs['units']
            == 'seconds since 2000-00-00T12:34:56'
        )

        # The coordinates was updated, so should be the value in the configuration file
        assert (
            test_datatree['/variable_one'].attrs['coordinates']
            == 'time latitude longitude'
        )

        # grid_mapping is a new attribute added due to the configuration file
        assert (
            test_datatree['/variable_one'].attrs['grid_mapping']
            == '/EASE2_north_polar_projection_36km'
        )


def test_update_metadata_attributes_deletion(sample_netcdf4_file, sample_varinfo):
    """Check that an existing attribute can be deleted.

    Also ensure that no error is raised when trying to delete an attribute that does
    not exist. This tests also ensures that the function can handle nested
    variables.

    The `decode_coords` kwarg has been used to ensure `xarray` doesn't remove
    the `coordinates` metadata attribute and use it to define internal `xarray`
    objects instead.

    """
    with xr.open_datatree(
        sample_netcdf4_file, decode_times=False, decode_coords=False
    ) as test_datatree:
        # First call the function under test:
        update_metadata_attributes(
            test_datatree, '/sub_group/variable_two', sample_varinfo
        )

        # Check outputs from the function:
        # Only coordinates should remain as "delete" should have been removed
        assert set(test_datatree['/sub_group/variable_two'].attrs.keys()) == set(
            ['coordinates']
        )

        # coordinates had no overrides, so should be unchanged
        assert (
            test_datatree['/sub_group/variable_two'].attrs['coordinates']
            == 'time latitude longitude'
        )


def test_update_metadata_attributes_ignore_temporary_variables(
    sample_netcdf4_file, sample_varinfo
):
    """Ensure temporary attributes are not added to the variable."""
    with xr.open_datatree(
        sample_netcdf4_file, decode_times=False, decode_coords=False
    ) as test_datatree:
        # First call the function under test:
        update_metadata_attributes(
            test_datatree, '/sub_group/variable_four', sample_varinfo
        )

        # Check outputs from the function:
        # Only coordinates should remain as "_*temp" should be ignored
        assert set(test_datatree['/sub_group/variable_four'].attrs.keys()) == set(
            ['coordinates']
        )

        # The coordinates was updated, so should be the value in the configuration file
        assert (
            test_datatree['/sub_group/variable_four'].attrs['coordinates']
            == 'time latitude longitude'
        )


@pytest.mark.parametrize(
    'attr, expected',
    [
        ('_*attr', True),
        ('attr', False),
        ('_attr', False),
        ('*attr', False),
        ('', False),
        ('_*', False),
    ],
)
def test_is_temporary_attribute(attr, expected):
    """Ensure correct evaluation of temporary attributes."""
    assert is_temporary_attribute(attr) is expected


def test_get_matching_groups_and_variables(sample_varinfo):
    """Ensure variables matching the override rules, and missing variables are found."""
    matching_items, missing_variables = get_matching_groups_and_variables(
        sample_varinfo
    )

    # Each of the following matches a rule from the configuration file, trying
    # to check: the root group, a sub group, a variable in the root group and
    # a nested variable.
    assert matching_items == set(
        [
            '/',
            '/sub_group',
            '/variable_one',
            '/sub_group/variable_two',
            '/sub_group/variable_four',
        ]
    )

    # The /EASE2_north_polar_projection_36km variable is specifically included in the
    # configuration file to test missing variable behaviour.
    assert missing_variables == set(
        [
            '/EASE2_north_polar_projection_36km',
        ]
    )


@freeze_time('2000-01-02T03:04:05+00:00')
def test_annotate_granule(
    sample_netcdf4_file,
    expected_output_netcdf4_file,
    temp_output_file_path,
    varinfo_config_file,
    temp_dir,
    mocker,
):
    """Confirm that a granule has all metadata updated as expected.

    This test uses the "TEST01" collection short name to ensure that all rules
    in the configuration file are applied to the input granule, and metadata
    attributes are either added, updated or deleted.

    """
    get_spatial_dimension_variables_mock = mocker.patch(
        'metadata_annotator.annotate.get_spatial_dimension_variables'
    )
    get_spatial_dimension_variables_mock.return_value = set()

    get_dimension_index_map_mock = mocker.patch(
        'metadata_annotator.annotate.get_dimension_index_map'
    )
    get_dimension_index_map_mock.return_value = None

    get_request_url_attribute_mock = mocker.patch(
        'metadata_annotator.history_functions.get_request_url_attribute'
    )
    get_request_url_attribute_mock.return_value = path_join(
        temp_dir, 'expected_output.nc'
    )

    annotate_granule(
        sample_netcdf4_file, temp_output_file_path, varinfo_config_file, 'TEST01'
    )

    with (
        xr.open_datatree(temp_output_file_path, decode_times=False) as results_datatree,
        xr.open_datatree(
            expected_output_netcdf4_file, decode_times=False
        ) as expected_datatree,
    ):
        assert results_datatree.identical(expected_datatree)


def test_annotate_granule_no_changes(
    sample_netcdf4_file,
    temp_output_file_path,
    varinfo_config_file,
):
    """Confirm that a granule is unchanged if there are no overrides for it.

    The collection short name is set to something that will not match any of
    the configuration file overrides.

    """
    annotate_granule(
        sample_netcdf4_file,
        temp_output_file_path,
        varinfo_config_file,
        'OTHER_SHORT_NAME',
    )

    with (
        xr.open_datatree(sample_netcdf4_file, decode_times=False) as expected_datatree,
        xr.open_datatree(temp_output_file_path, decode_times=False) as results_datatree,
    ):
        assert results_datatree.identical(expected_datatree)


def test_annotate_granule_variable_exclusions_only(
    sample_netcdf4_file_test05,
    expected_output_netcdf4_file_test05,
    temp_output_file_path,
    varinfo_config_file,
    mocker,
):
    """Confirm that a granule with only variable exclusion configuration is updated."""
    _ = mocker.patch('metadata_annotator.annotate.update_history_metadata')
    annotate_granule(
        sample_netcdf4_file_test05,
        temp_output_file_path,
        varinfo_config_file,
        'TEST05',
    )

    with (
        xr.open_datatree(
            expected_output_netcdf4_file_test05, decode_times=False
        ) as expected_datatree,
        xr.open_datatree(temp_output_file_path, decode_times=False) as results_datatree,
    ):
        assert results_datatree.identical(expected_datatree)


def test_annotate_granule_with_dimension_variable_updates(temp_output_file_path):
    """Confirm that a granule has all metadata updated as expected.

    This test uses the sample SPL3FTP collection.

    """
    annotate_granule(
        'tests/data/SC_SPL3FTP_spatially_subsetted.nc4',
        temp_output_file_path,
        'metadata_annotator/earthdata_varinfo_config.json',
        'SPL3FTP',
    )

    with (
        xr.open_datatree(temp_output_file_path, decode_times=False) as datatree,
    ):
        # Ensure that the attributes are updated.
        assert (
            set(datatree['/Freeze_Thaw_Retrieval_Data_Global'].dataset['y'].attrs)
            == set(datatree['/Freeze_Thaw_Retrieval_Data_Global'].dataset['x'].attrs)
            == set(
                [
                    'axis',
                    'dimensions',
                    'grid_mapping',
                    'long_name',
                    'standard_name',
                    'type',
                    'units',
                ]
            )
        )


def test_annotate_granule_with_existing_coordinate_variables(
    temp_output_file_path,
):
    """Confirm dimension renaming works when coordinate variables already exist.

    This test uses a subset of a VIIRS D1F granule (VJ110D1F).
    The HDF-EOS5 data fields have no dimension scales, so their dimensions are
    anonymous, while the latitude and longitude variables are present as
    one-dimensional variables in the same group. The existing lat/lon variables
    become coordinates when the anonymous dimensions are swapped for them.

    """
    input_file_path = 'tests/data/VJ110D1F.A2026244.002.2026245085124_subsetted.h5'
    data_fields = '/HDFEOS/GRIDS/VIIRS_Daily_SnowCover_CMG/Data Fields'

    annotate_granule(
        input_file_path,
        temp_output_file_path,
        'metadata_annotator/earthdata_varinfo_config.json',
        'VJ110D1F',
    )

    with (
        xr.open_datatree(
            input_file_path,
            engine='h5netcdf',
            decode_coords=False,
            mask_and_scale=False,
        ) as input_datatree,
        xr.open_datatree(
            temp_output_file_path,
            engine='h5netcdf',
            decode_coords=False,
            mask_and_scale=False,
        ) as output_datatree,
    ):
        input_group = input_datatree[data_fields]
        output_group = output_datatree[data_fields]

        # The input has anonymous dimensions and no coordinates:
        assert set(input_group.dims) == set(['phony_dim_0', 'phony_dim_1'])
        assert set(input_group.coords) == set()

        # The output has the existing lat and lon variables as coordinates:
        assert set(output_group.dims) == set(['lat', 'lon'])
        assert set(output_group.coords) == set(['lat', 'lon'])

        for variable_name in ['CGF_NDSI_Snow_Cover', 'Cloud_Persistence']:
            assert output_group[variable_name].dims == ('lat', 'lon')
            assert output_group[variable_name].attrs['coordinates'] == 'lat lon'
            assert output_group[variable_name].attrs['dimensions'] == 'lat lon'
            np.testing.assert_array_equal(
                output_group[variable_name].values,
                input_group[variable_name].values,
            )

        assert output_group['lat'].dims == ('lat',)
        assert output_group['lat'].attrs['standard_name'] == 'latitude'
        assert output_group['lat'].attrs['axis'] == 'Y'
        assert output_group['lat'].attrs['units'] == 'degrees_north'
        np.testing.assert_array_equal(
            output_group['lat'].values, input_group['lat'].values
        )

        assert output_group['lon'].dims == ('lon',)
        assert output_group['lon'].attrs['standard_name'] == 'longitude'
        assert output_group['lon'].attrs['axis'] == 'X'
        assert output_group['lon'].attrs['units'] == 'degrees_east'
        np.testing.assert_array_equal(
            output_group['lon'].values, input_group['lon'].values
        )


def test_update_group_and_variable_attributes() -> None:
    """Confirm the attributes are updated for existing variables.

    This is based on configuration including pseudo dimension variables.

    """
    with xr.open_datatree('tests/data/SC_SPL3FTP_spatially_subsetted.nc4') as datatree:
        items_to_update = [
            '/Freeze_Thaw_Retrieval_Data_Global/surface_flag',
        ]

        granule_varinfo = VarInfoFromNetCDF4(
            'tests/data/SC_SPL3FTP_spatially_subsetted.nc4',
            short_name='SPL3FTP',
            config_file='metadata_annotator/earthdata_varinfo_config.json',
        )
        update_group_and_variable_attributes(datatree, items_to_update, granule_varinfo)

        # Check attributes expected are added.
        assert all(
            item
            in datatree['/Freeze_Thaw_Retrieval_Data_Global/surface_flag'].attrs.keys()
            for item in ['grid_mapping', 'dimensions']
        )


def test_update_dimension_names() -> None:
    """Verify that the dimension names are renamed as expected."""
    with xr.open_datatree('tests/data/SC_SPL3FTP_spatially_subsetted.nc4') as datatree:
        variable_to_update = '/Freeze_Thaw_Retrieval_Data_Global/transition_direction'
        datatree[variable_to_update] = datatree[variable_to_update].assign_attrs(
            dimensions='y x'
        )
        update_dimension_names(datatree, variable_to_update)

        # Check dimension renames are as expected.
        assert set(
            datatree['/Freeze_Thaw_Retrieval_Data_Global/transition_direction'].dims
        ) == set(['y', 'x'])

        # Check for incorrect dimensions list
        datatree[variable_to_update] = datatree[variable_to_update].assign_attrs(
            dimensions='am_pm y x'
        )
        with pytest.raises(InvalidDimensionsConfiguration):
            update_dimension_names(datatree, variable_to_update)


def test_update_dimension_names_existing_coordinate_variables() -> None:
    """Verify a dimension is swapped for an existing variable of the new name.

    When a new dimension name matches a 1-D variable along the renamed
    dimension in the same group, that variable becomes a coordinate
    for every variable in the group sharing the dimension. A new name that
    does not match a variable is applied only to the variable being updated.

    """
    datatree = xr.DataTree(xr.Dataset())
    datatree['/group'] = xr.Dataset(
        data_vars={
            'science_variable': xr.DataArray(
                np.ones((2, 3)),
                dims=['phony_dim_0', 'phony_dim_1'],
                attrs={'dimensions': 'lat x'},
            ),
            'other_variable': xr.DataArray(
                np.zeros((2, 3)),
                dims=['phony_dim_0', 'phony_dim_1'],
            ),
            'lat': xr.DataArray(np.array([1.0, 2.0]), dims=['phony_dim_0']),
        },
    )

    update_dimension_names(datatree, '/group/science_variable')

    # The existing lat variable is now a coordinate of both variables, while
    # the x dimension is renamed only on the updated variable:
    assert datatree['/group/science_variable'].dims == ('lat', 'x')
    assert datatree['/group/other_variable'].dims == ('lat', 'phony_dim_1')
    assert set(datatree['/group'].coords) == set(['lat'])
    assert datatree['/group/lat'].dims == ('lat',)
    np.testing.assert_array_equal(datatree['/group/lat'].values, [1.0, 2.0])


def test_update_dimension_names_square_grid_raises() -> None:
    """Verify a square grid with existing coordinate variables is rejected.

    Without dimension scales, one-dimensional variables of the same length land
    on the same anonymous dimension, so lat and lon cannot be told apart.

    """
    datatree = xr.DataTree(xr.Dataset())
    datatree['/group'] = xr.Dataset(
        data_vars={
            'science_variable': xr.DataArray(
                np.ones((2, 2)),
                dims=['phony_dim_0', 'phony_dim_1'],
                attrs={'dimensions': 'lat lon'},
            ),
            'lat': xr.DataArray(np.array([1.0, 2.0]), dims=['phony_dim_0']),
            'lon': xr.DataArray(np.array([3.0, 4.0]), dims=['phony_dim_0']),
        },
    )

    with pytest.raises(AmbiguousDimensionVariables) as exception_info:
        update_dimension_names(datatree, '/group/science_variable')

    assert '"lat" and "lon"' in exception_info.value.message


def test_create_new_variable() -> None:
    """Test if a new variable is successfully created."""
    with xr.open_datatree('tests/data/SC_SPL3FTP_spatially_subsetted.nc4') as datatree:
        variable_to_create = '/EASE2_global_projection_36km'

        granule_varinfo = VarInfoFromNetCDF4(
            'tests/data/SC_SPL3FTP_spatially_subsetted.nc4',
            short_name='SPL3FTP',
            config_file='metadata_annotator/earthdata_varinfo_config.json',
        )
        create_new_variable(datatree, variable_to_create, granule_varinfo)

        # Check if the new variable is created.
        assert 'EASE2_global_projection_36km' in datatree['/'].data_vars

        # Check if attributes are updated for the variable.
        assert set(datatree['/EASE2_global_projection_36km'].attrs.keys()) == set(
            [
                'false_easting',
                'false_northing',
                'grid_mapping_name',
                'longitude_of_central_meridian',
                'standard_parallel',
                'inverse_flattening',
                'semi_minor_axis',
                'semi_major_axis',
                'horizontal_datum_name',
            ]
        )


def test_get_dimension_variables() -> set[str]:
    """Ensure return of dimension variables."""
    with xr.open_datatree('tests/data/SC_SPL3FTP_spatially_subsetted.nc4') as datatree:
        dimension_variables = get_dimension_variables(datatree)
        assert dimension_variables == set(
            [
                '/Freeze_Thaw_Retrieval_Data_Global/dim0',
                '/Freeze_Thaw_Retrieval_Data_Global/dim1',
                '/Freeze_Thaw_Retrieval_Data_Global/dim2',
            ]
        )


def test_update_spatial_dimension_values(
    sample_netcdf4_file_test02, sample_varinfo_test02
) -> None:
    """Ensure spatial dimension values are updated as expected."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        variables = {'/x', '/y'}
        update_spatial_dimension_values(test_datatree, variables, sample_varinfo_test02)
        expected_x_result = np.array([-8802000, -8766000, -8730001], dtype=np.float64)
        expected_y_result = np.array([8802000, 8766000, 8730000], dtype=np.float64)
        assert np.allclose(test_datatree['x'], expected_x_result)
        assert np.allclose(test_datatree['y'], expected_y_result)


def test_update_spatial_dimension_values_missing_dimension(
    sample_netcdf4_file_test02, sample_varinfo_test02
) -> None:
    """Ensure exception is raised if dimension variable is missing."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        with pytest.raises(Exception):
            variables = {'/missing_dimension'}
            update_spatial_dimension_values(
                test_datatree, variables, sample_varinfo_test02
            )


def test_get_spatial_dimension_variables(sample_netcdf4_file_test02) -> None:
    """Ensure only spatial variable dimensions are returned."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        variables = {'/x', '/y', '/variable_two'}
        assert get_spatial_dimension_variables(test_datatree, variables) == {'/x', '/y'}


def test_get_spatial_dimension_variables_no_matches(sample_netcdf4_file_test02) -> None:
    """Ensure an empty set is returned when no spatial dimensions are present."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        variables = {'/variable_two'}
        assert get_spatial_dimension_variables(test_datatree, variables) == set()


def test_get_grid_start_index_uses_subset_index_reference(
    sample_netcdf4_file_test02, sample_varinfo_test02
) -> None:
    """Ensure the expected grid start index is returned for a given dimension."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        assert (
            get_grid_start_index(test_datatree, None, '/x', sample_varinfo_test02) == 5
        )


def test_get_grid_start_index_uses_history_subset_index_ranges(
    sample_netcdf4_file_test03, sample_varinfo_test03
) -> None:
    """Ensure the expected grid start index is returned for a given dimension."""
    with xr.open_datatree(
        sample_netcdf4_file_test03, decode_times=False
    ) as test_datatree:
        assert get_grid_start_index(test_datatree, {}, '/x', sample_varinfo_test03) == 0
        assert (
            get_grid_start_index(test_datatree, {'/y': 10}, '/y', sample_varinfo_test03)
            == 10
        )


def test_get_grid_start_index_missing_configuration(
    sample_netcdf4_file_test02, sample_varinfo_test02
) -> None:
    """Ensure the expected exception is raised when required configuration is missing.

    The method used to determine the grid offset index is determined based off the
    dimension's attributes configured in earthdata-varinfo. Currently, the attribute
    'subset_index_reference' is the only supported attribute. If it is missing, the
    'MissingStartIndexConfiguration' should be raised.

    """
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        with pytest.raises(MissingStartIndexConfiguration):
            get_grid_start_index(
                test_datatree, None, '/variable_two', sample_varinfo_test02
            )


def test_get_start_index_from_row_col_variable(sample_netcdf4_file_test02) -> None:
    """Ensure the expected start index is returned for a given row/col variable."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        assert (
            get_start_index_from_row_col_variable(test_datatree, 'EASE_column_index')
            == 5
        )


def test_get_start_index_from_row_col_variable_missing_reference(
    sample_netcdf4_file_test02,
) -> None:
    """Ensure the expected exception is raised when the index reference is invalid."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        with pytest.raises(MissingSubsetIndexReference):
            get_start_index_from_row_col_variable(test_datatree, 'missing_variable')


def test_get_start_index_from_row_col_variable_invalid_index_shape(
    sample_netcdf4_file_test02,
) -> None:
    """Ensure the expected exception is raised when index variable shape is invalid."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        with pytest.raises(InvalidSubsetIndexShape):
            get_start_index_from_row_col_variable(test_datatree, 'x')


def test_get_spatial_dimension_type(sample_netcdf4_file_test02) -> None:
    """Ensure the correct spatial dimension type is returned."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        assert get_spatial_dimension_type(test_datatree['x']) == 'x'
        assert get_spatial_dimension_type(test_datatree['y']) == 'y'


def test_get_spatial_dimension_type_invalid_standard_name(
    sample_netcdf4_file_test02,
) -> None:
    """Ensure an exception is raised when an invalid standard_name is encountered."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        with pytest.raises(InvalidDimensionAttribute):
            get_spatial_dimension_type(test_datatree['variable_one'])


def test_get_spatial_dimension_type_missing_standard_name(
    sample_netcdf4_file_test02,
) -> None:
    """Ensure an exception is raised when a standard_name attribute is missing."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        with pytest.raises(MissingDimensionAttribute):
            get_spatial_dimension_type(test_datatree['variable_two'])


def test_get_geotransform_config(
    sample_netcdf4_file_test02, sample_varinfo_test02
) -> None:
    """Ensure the expected geotransform list is returned."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        expected_geotransform = [-9000000, 36000, 0, 9000000, 0, -36000]
        assert (
            get_geotransform_config(test_datatree['x'], sample_varinfo_test02)
            == expected_geotransform
        )


def test_get_geotransform_config_missing_grid_mapping_reference(
    sample_netcdf4_file_test02, sample_varinfo_test02
) -> None:
    """Ensure the expected geotransform list is returned."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        with pytest.raises(MissingDimensionAttribute):
            get_geotransform_config(
                test_datatree['variable_two'], sample_varinfo_test02
            )


def test_get_geotransform_config_invalid_grid_mapping_reference(
    sample_varinfo_test02,
) -> None:
    """Ensure an exception is raised when there is an invalid grid_mapping reference."""
    data_array = xr.DataArray([], attrs={'grid_mapping': 'fake_grid_mapping_variable'})
    with pytest.raises(InvalidGridMappingReference):
        get_geotransform_config(data_array, sample_varinfo_test02)


def test_get_geotransform_config_missing_master_geotransform(
    sample_netcdf4_file_test02, sample_varinfo_test02
) -> None:
    """Ensure an exception is raised when master_geotransform attribute is missing."""
    with xr.open_datatree(
        sample_netcdf4_file_test02, decode_times=False
    ) as test_datatree:
        with pytest.raises(MissingDimensionAttribute):
            get_geotransform_config(
                test_datatree['variable_one'], sample_varinfo_test02
            )


def test_get_referenced_variables(sample_varinfo_test02):
    """Ensure the expected referenced variable set is returned."""
    expected_result = {
        '/EASE2_north_polar_projection_36km',
        '/EASE2_variable_missing_geotransform',
        '/ancillary_variable_one',
        '/ancillary_variable_two',
    }
    assert (
        get_referenced_variables(
            sample_varinfo_test02, ['grid_mapping', 'ancillary_variables']
        )
        == expected_result
    )


def test_update_dimension_variables(
    varinfo_config_file,
    temp_dir,
):
    """Ensure the dimension variables are updated correctly."""
    file_name = path_join(temp_dir, 'test_input_04.nc')
    sample_datatree = xr.DataTree(xr.Dataset())
    sample_datatree['/sub_group'] = xr.Dataset(
        attrs={'short_name': 'TEST04'},
        data_vars={
            'variable_one': xr.DataArray(
                np.ones((3, 3)),
                attrs={'dimensions': 'y x'},
                dims=['y_old', 'x_old'],
            ),
            'x_old': xr.DataArray(
                np.array([0, 1, 2]),
                dims=['x_old'],
            ),
            'y_old': xr.DataArray(
                np.array([0, 1, 2]),
                dims=['y_old'],
            ),
        },
    )
    sample_datatree.to_netcdf(file_name, encoding=None)

    varinfo = VarInfoFromNetCDF4(
        file_name, config_file=varinfo_config_file, short_name='TEST04'
    )

    expected_x_attributes = {
        'standard_name': 'projection_x_coordinate',
        'long_name': 'x coordinate of projection',
        'dimensions': 'x',
        'axis': 'X',
        'units': 'm',
        'type': 'float64',
        'grid_mapping': '/EASE2_north_polar_projection_3km',
    }
    expected_y_attributes = {
        'standard_name': 'projection_y_coordinate',
        'long_name': 'y coordinate of projection',
        'dimensions': 'y',
        'axis': 'Y',
        'units': 'm',
        'type': 'float64',
        'grid_mapping': '/EASE2_north_polar_projection_3km',
    }
    expected_x_values = np.array([-8998500.0, -8995500.0, -8992500.0], dtype=np.float64)
    expected_y_values = np.array([8998500.0, 8995500.0, 8992500.0], dtype=np.float64)
    with patch(
        'metadata_annotator.annotate.get_dimension_index_map',
        return_value={'/sub_group/y': 0, '/sub_group/x': 0},
    ):
        with xr.open_datatree(file_name, decode_times=False) as test_datatree:
            variables_to_create = {'/sub_group/x', '/sub_group/y'}
            items_to_update = {'/sub_group/variable_one'}
            update_dimension_variables(
                test_datatree,
                items_to_update,
                variables_to_create,
                varinfo,
            )
            assert (
                test_datatree['sub_group'].dataset['x'].attrs == expected_x_attributes
            )
            assert (
                test_datatree['sub_group'].dataset['y'].attrs == expected_y_attributes
            )
            assert np.allclose(
                test_datatree['sub_group'].dataset['x'], expected_x_values
            )
            assert np.allclose(
                test_datatree['sub_group'].dataset['y'], expected_y_values
            )


@pytest.mark.parametrize(
    'group_name',
    [
        '/',
        '/sub_group',
        '/sub_group/nested_group',
    ],
)
def test_delete_item(sample_netcdf4_file_test05, group_name):
    """Ensure correct variables are deleted from the datatree."""
    with xr.open_datatree(
        sample_netcdf4_file_test05, decode_times=False
    ) as test_datatree:
        variable_name = 'string_time_utc_seconds'
        if group_name == '/':
            full_path = f'/{variable_name}'
        else:
            full_path = f'{group_name}/{variable_name}'

        # check that variable is in datatree before deletion
        assert variable_name in test_datatree[group_name].ds.data_vars
        initial_var_count = len(test_datatree[group_name].ds.data_vars)

        delete_item(test_datatree, full_path)
        assert variable_name not in test_datatree[group_name].ds.data_vars
        assert len(test_datatree[group_name].ds.data_vars) == initial_var_count - 1


def test_get_excluded_items(mocker):
    """Matching items are returned longest path first; the root group is ignored."""
    granule_varinfo = mocker.Mock()
    granule_varinfo.groups = {
        '/': None,
        '/HDFEOS': None,
        '/HDFEOS INFORMATION': None,
        '/HDFEOS/GRIDS': None,
        '/HDFEOS/GRIDS/MOD_Grid_Seaice_1km': None,
    }
    granule_varinfo.is_excluded_science_variable.side_effect = (
        lambda path: path == '/' or path.startswith('/HDFEOS/')
    )
    granule_varinfo.get_excluded_science_variables.return_value = {
        '/HDFEOS/GRIDS/MOD_Grid_Seaice_1km/XDim'
    }

    assert get_excluded_items(granule_varinfo) == [
        '/HDFEOS/GRIDS/MOD_Grid_Seaice_1km/XDim',
        '/HDFEOS/GRIDS/MOD_Grid_Seaice_1km',
        '/HDFEOS/GRIDS',
    ]


@pytest.mark.parametrize('short_name, expected', CELL_CENTER_CONFIGURATION_CASES)
def test_hdfeos_information_exclusion_configuration(
    sample_netcdf4_file, short_name, expected
):
    """The HDFEOS INFORMATION group is excluded only for the affected collections."""
    granule_varinfo = VarInfoFromNetCDF4(
        sample_netcdf4_file,
        short_name=short_name,
        config_file='metadata_annotator/earthdata_varinfo_config.json',
    )

    excluded = granule_varinfo.is_excluded_science_variable('/HDFEOS INFORMATION')
    assert excluded is expected


@pytest.mark.parametrize('short_name, expected', CELL_CENTER_CONFIGURATION_CASES)
def test_shift_to_cell_centers_configuration(sample_netcdf4_file, short_name, expected):
    """XDim and YDim of every grid are tagged only for the affected collections."""
    granule_varinfo = VarInfoFromNetCDF4(
        sample_netcdf4_file,
        short_name=short_name,
        config_file='metadata_annotator/earthdata_varinfo_config.json',
    )

    tagged_patterns = {
        pattern
        for pattern, attributes in granule_varinfo.cf_config.metadata_overrides.items()
        if attributes.get('_*shift_to_cell_centers') == 'true'
    }
    expected_patterns = {'/HDFEOS/GRIDS/[^/]+/(XDim|YDim)$'} if expected else set()
    assert tagged_patterns == expected_patterns


def test_annotate_granule_deletes_hdfeos_information(temp_dir, temp_output_file_path):
    """The HDFEOS INFORMATION group is removed from annotated MOD29P1D output."""
    struct_metadata = 'GROUP=SwathStructure\nEND_GROUP=SwathStructure'
    datatree = build_mod29p1d_datatree()
    datatree['/HDFEOS INFORMATION'] = xr.DataTree(
        xr.Dataset(
            {'StructMetadata.0': ((), struct_metadata)},
            attrs={'HDFEOSVersion': 'HDFEOS_5.1.16'},
        )
    )
    input_file_path = path_join(temp_dir, 'MOD29P1D_sample.h5')
    datatree.to_netcdf(input_file_path, engine='h5netcdf')

    annotate_granule(
        input_file_path,
        temp_output_file_path,
        'metadata_annotator/earthdata_varinfo_config.json',
        'MOD29P1D',
    )

    with xr.open_datatree(
        temp_output_file_path, decode_coords=False, engine='h5netcdf'
    ) as output:
        assert 'HDFEOS INFORMATION' not in output.children
        assert 'XDim_bnds' in output[MOD29P1D_GRID_PATH]


@pytest.mark.parametrize(
    'ancestor_path, dim_name, expected',
    [('/', 'x', '/x'), ('/sub_group', 'x', '/sub_group/x')],
)
def test_construct_dim_path(ancestor_path, dim_name, expected):
    """Verify the correct full dimension path is constructed."""
    assert construct_dim_path(ancestor_path, dim_name) == expected


@pytest.mark.parametrize(
    'variable_path, expected', [('/variable_one', True), ('/variable_two', False)]
)
def test_has_dimension_override(varinfo_config_file, temp_dir, variable_path, expected):
    """Ensure variables correctly evaluated to contain non-null dimensions override."""
    file_name = path_join(temp_dir, 'test_input.nc')
    sample_datatree = xr.DataTree(
        dataset=xr.Dataset(
            attrs={'short_name': 'TEST06'},
            data_vars={
                'variable_one': xr.DataArray([]),
                'variable_two': xr.DataArray([]),
            },
        ),
    )
    sample_datatree.to_netcdf(file_name, encoding=None)
    varinfo = VarInfoFromNetCDF4(
        file_name, config_file=varinfo_config_file, short_name='TEST06'
    )
    assert has_dimension_override(varinfo, variable_path) == expected


@pytest.mark.parametrize(
    'variables_to_create, expected',
    [
        (
            {'/y_root', '/sub_group/y', '/missing/dimension/z'},
            {'/y_root', '/sub_group/y'},
        ),
        (set(), set()),
    ],
)
def test_get_new_dimension_variables(
    sample_netcdf4_file_test07, variables_to_create, expected
):
    """Ensure the correct dimensions are returned.

    This test ensures that the dimension variables present in both the datatree and the
    `variables_to_create` set are returned.
    """
    with xr.open_datatree(sample_netcdf4_file_test07) as test_datatree:
        assert (
            get_new_dimension_variables(test_datatree, variables_to_create) == expected
        )


@pytest.mark.parametrize(
    'variable_path',
    [
        ('/x_root'),
        ('/y_root'),
        ('/sub_group/x'),
        ('/sub_group/y'),
    ],
)
def test_ensure_dimension_node_exists(sample_netcdf4_file_test07, variable_path):
    """Verify a DataTree node is created for a dimension variable.

    For each dimension path, the test confirms that the variable does not initially
    exist as a node in the corresponding group, then ensures that the function
    creates it successfully.
    """
    with xr.open_datatree(sample_netcdf4_file_test07) as datatree:
        group_path, variable_name = path_split(variable_path)
        assert variable_name not in datatree[group_path]
        ensure_dimension_node_exists(datatree, variable_path)
        assert variable_name in datatree[group_path]


def test_copy_shared_dimensions_to_parent(temp_dir):
    """Ensure dimension variables are copied to their configured parent group."""
    file_name = path_join(temp_dir, 'test_input.nc')
    sample_datatree = xr.DataTree(dataset=xr.Dataset())
    sample_datatree['/sub_group'] = xr.Dataset(
        data_vars={'variable_one': xr.DataArray(np.ones((3, 3)), dims=['y', 'x'])}
    )
    sample_datatree.to_netcdf(file_name, encoding=None)
    with xr.open_datatree(file_name) as test_datatree:
        variables_to_create = set(['/x', '/y'])
        # This inital check confirms the dimension variables are not present in the
        # configured parent group before being processed.
        for variable in variables_to_create:
            group_path, variable_name = path_split(variable)
            assert variable_name not in test_datatree[group_path]

        copy_shared_dimensions_to_parent(test_datatree, variables_to_create)
        for variable in variables_to_create:
            group_path, variable_name = path_split(variable)
            assert variable_name in test_datatree[group_path]


def build_mod29p1d_datatree() -> xr.DataTree:
    """Return a MOD29P1D-style DataTree with 10 x 10 cells of 1000 m.

    As in MOD29P1D, XDim and YDim hold the upper-left corner of each cell. XDim
    runs east from 0 m (0, 1000, ..., 9000) and YDim runs south from 10000 m
    (10000, 9000, ..., 1000).

    """
    corners = 1000.0 * np.arange(10)
    return xr.DataTree.from_dict(
        {
            MOD29P1D_GRID_PATH: xr.Dataset(
                coords={
                    'XDim': (
                        'XDim',
                        corners,
                        {'standard_name': 'projection_x_coordinate', 'units': 'm'},
                    ),
                    'YDim': (
                        'YDim',
                        10000.0 - corners,
                        {'standard_name': 'projection_y_coordinate', 'units': 'm'},
                    ),
                }
            ),
            f'{MOD29P1D_GRID_PATH}/Data Fields': xr.Dataset(
                {
                    'Ice_Surface_Temperature': (
                        ('YDim', 'XDim'),
                        np.zeros((10, 10), dtype=np.uint16),
                    )
                }
            ),
        }
    )


@pytest.mark.parametrize(
    'variable_name, expected_first, expected_last',
    [
        # XDim corners 0 ... 9000 m move half a cell (500 m) east.
        ('XDim', 500.0, 9500.0),
        # YDim corners 10000 ... 1000 m move half a cell (500 m) south.
        ('YDim', 9500.0, 500.0),
    ],
)
def test_shift_to_cell_centers(mocker, variable_name, expected_first, expected_last):
    """Corner values move half a pixel to cell centers and bounds created."""
    datatree = build_mod29p1d_datatree()
    variable_path = f'{MOD29P1D_GRID_PATH}/{variable_name}'
    attributes = dict(datatree[variable_path].attrs)
    granule_varinfo = mocker.Mock()
    granule_varinfo.cf_config.get_metadata_overrides.return_value = {
        '_*shift_to_cell_centers': 'true'
    }

    shift_to_cell_centers(datatree, {variable_path}, granule_varinfo)

    values = datatree[variable_path].values
    assert values[0] == expected_first
    assert values[-1] == expected_last
    assert values.dtype == np.float64
    assert datatree[variable_path].attrs == attributes | {
        'bounds': f'{variable_name}_bnds'
    }


def test_shift_to_cell_centers_not_configured(mocker):
    """Coordinates without the temporary attribute are left unchanged."""
    datatree = build_mod29p1d_datatree()
    variable_path = f'{MOD29P1D_GRID_PATH}/XDim'
    expected = datatree[variable_path].values.copy()
    granule_varinfo = mocker.Mock()
    granule_varinfo.cf_config.get_metadata_overrides.return_value = {}

    shift_to_cell_centers(datatree, {variable_path}, granule_varinfo)

    np.testing.assert_array_equal(datatree[variable_path].values, expected)
    assert 'XDim_bnds' not in datatree[MOD29P1D_GRID_PATH]


@pytest.mark.parametrize(
    'x_values',
    [
        # The third corner is 100 m (10% of a cell) east of a regular grid.
        np.array([0.0, 1000.0, 2100.0]),
        np.array([0.0]),
    ],
    ids=['uneven', 'single_value'],
)
def test_shift_to_cell_centers_irregular_spacing(mocker, x_values):
    """A configured coordinate that is not a regular grid raises an exception."""
    variable_path = f'{MOD29P1D_GRID_PATH}/XDim'
    datatree = xr.DataTree.from_dict(
        {MOD29P1D_GRID_PATH: xr.Dataset(coords={'XDim': x_values})}
    )
    granule_varinfo = mocker.Mock()
    granule_varinfo.cf_config.get_metadata_overrides.return_value = {
        '_*shift_to_cell_centers': 'true'
    }

    with pytest.raises(IrregularCoordinateSpacing) as exception_info:
        shift_to_cell_centers(datatree, {variable_path}, granule_varinfo)

    assert variable_path in exception_info.value.message


def test_annotate_granule_shift_to_cell_centers(temp_dir, temp_output_file_path):
    """The annotated MOD29P1D output holds cell centers and bounds."""
    input_file_path = path_join(temp_dir, 'MOD29P1D_sample.h5')
    build_mod29p1d_datatree().to_netcdf(input_file_path, engine='h5netcdf')

    annotate_granule(
        input_file_path,
        temp_output_file_path,
        'metadata_annotator/earthdata_varinfo_config.json',
        'MOD29P1D',
    )

    with xr.open_datatree(
        temp_output_file_path, decode_coords=False, engine='h5netcdf'
    ) as output:
        # The first cell has its upper-left corner at (0, 10000) m: its center is
        # at (500, 9500) m, and its XDim edges are 0 and 1000 m.
        x_values = output[f'{MOD29P1D_GRID_PATH}/XDim']
        assert float(x_values[0]) == 500.0
        assert float(output[f'{MOD29P1D_GRID_PATH}/YDim'][0]) == 9500.0
        assert '_*shift_to_cell_centers' not in x_values.attrs
        assert x_values.attrs['bounds'] == 'XDim_bnds'
        x_bounds = output[f'{MOD29P1D_GRID_PATH}/XDim_bnds']
        assert x_bounds.values[0].tolist() == [0.0, 1000.0]
