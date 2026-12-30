"""Pictures on dice and on the back of cards. The server says who may use which ones and hands them out; this device
keeps them, so that they also work without a connection. None of them are part of the game itself."""
from .net import read_picture


class Skins:
    def __init__(self, settings, folder, load):
        self.settings, self.folder = settings, folder
        self.load = load                        # (skin, file) -> the picture, or None if it is damaged
        self.pictures = {}                      # skin -> its picture
        self.asked = {}                         # (line, skin) we are waiting for
        for skin in settings.wear + settings.hold:
            self.get(skin)

    def path(self, skin):
        about = self.settings.skins.get(skin)
        return about and self.folder / f"{skin}-{about[1]}.png"

    def get(self, skin):
        """The picture, or None while there is none."""
        if skin and skin not in self.pictures:
            path = self.path(skin)
            picture = self.load(skin, path) if path and path.exists() else None
            if picture:
                self.pictures[skin] = picture
        return self.pictures.get(skin)

    def keep_up(self, line):
        """Every frame while signed in: what the server says about them, and what we still need."""
        cfg = self.settings
        if line.skins is not None:
            skins, wear, hold = line.skins
            line.skins = None
            for skin in [s for s in self.pictures if skins.get(s) != cfg.skins.get(s)]:
                del self.pictures[skin]
            if cfg.skin not in wear:            # a new one goes on at once
                cfg.skin = next((s for s in wear if s not in cfg.wear), "")
            if cfg.back not in hold:
                cfg.back = next((s for s in hold if s not in cfg.hold), "")
            cfg.skins, cfg.wear, cfg.hold = skins, wear, hold
            cfg.save()
            line.look(*cfg.look)
        while line.pictures:
            skin, data = line.pictures.popleft()
            path = self.path(skin)
            if path and read_picture(data) == cfg.skins[skin][1]:
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                except OSError:
                    pass
        for skin in {*cfg.wear, *cfg.hold, *line.wearing, *line.holding} & set(cfg.skins):
            if self.asked.get(skin) != (line, cfg.skins[skin]) and self.get(skin) is None:
                self.asked[skin] = line, cfg.skins[skin]
                line.say(t="skin", id=skin)

    def forget(self):
        """Signed out: they belong to the account."""
        cfg = self.settings
        cfg.wear, cfg.skin, cfg.hold, cfg.back = [], "", [], ""
