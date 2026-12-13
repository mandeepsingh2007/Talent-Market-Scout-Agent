def test_graph_builds():
    from app.graph import build_graph

    g = build_graph()
    assert g is not None