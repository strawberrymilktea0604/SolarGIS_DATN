import spatial_grid_index


def test_public_api_exports():
    assert {"SpatialGridIndex", "topological_grid_snap"} <= set(spatial_grid_index.__all__)
    assert all(callable(getattr(spatial_grid_index, name)) for name in spatial_grid_index.__all__)
