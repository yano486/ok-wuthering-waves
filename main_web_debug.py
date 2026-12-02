if __name__ == "__main__":
    from genshin_identity import install_identity

    install_identity()
    from genshin_updates import install_updates

    install_updates()
    from config import config
    from ok import OK

    config = config
    config["debug"] = True
    config["gui"] = {
        "type": "web",
        "launch_mode": "pywebview",  # default
    }
    ok = OK(config)
    ok.start()
