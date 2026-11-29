import spatial_grid_index


def test_public_api_exports():
    assert spatial_grid_index.__all__ == [
        "SpatialGridIndex",
        "topological_grid_snap",
        "mass_spring_refine",
    ]
    assert all(callable(getattr(spatial_grid_index, name)) for name in spatial_grid_index.__all__)
