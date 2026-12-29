"""Stands in for pygame on the phone, where Android does the drawing, sound and
input. The shared game code only needs these names; anything else is a mistake
and fails loudly."""
K_BACKSPACE, K_TAB, K_RETURN, K_ESCAPE, K_SPACE = 8, 9, 13, 27, 32
K_0 = 48
K_1, K_2, K_3 = 49, 50, 51
K_a, K_b, K_d, K_l, K_r, K_s = (ord(c) for c in "abdlrs")
K_F11 = 1073741892
K_KP1, K_KP_ENTER = 1073741913, 1073741912
SRCALPHA = 65536


class error(RuntimeError):
    pass


class Surface:
    pass


class key:
    @staticmethod
    def set_repeat(*_):
        pass
