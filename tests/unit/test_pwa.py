from aos.entrypoints.api.pwa_api import manifest


def test_the_app_manifest_takes_its_name_from_configuration() -> None:
    body = manifest("Someone")
    assert body["name"] == body["short_name"] == "Someone"
    assert body["display"] == "standalone"
    assert body["start_url"] == "/"
    icons = body["icons"]
    assert isinstance(icons, list)
    assert {"192x192", "512x512"} <= {icon["sizes"] for icon in icons}
