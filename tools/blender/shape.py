"""Ethan's base proportions and face targets, shared by the head and body builds."""

MACRO = dict(gender=1.0, age=0.58, muscle=0.66, weight=0.42, height=0.55, proportions=0.7)
RACE = {"caucasian": 0.82, "african": 0.08, "asian": 0.10}

FACE = {
    "head": {"head-square": .25, "head-rectangular": .2, "head-fat-decr": .3, "head-age-incr": .12},
    "chin": {"chin-width-incr": .3, "chin-prominent-incr": .2, "chin-bones-incr": .4, "chin-height-incr": .12, "chin-cleft-incr": .15},
    "nose": {"nose-hump-incr": .3, "nose-width1-incr": .1, "nose-point-down": .12, "nose-scale-depth-incr": .1},
    "mouth": {"mouth-scale-horiz-incr": .1, "mouth-upperlip-volume-decr": .15, "mouth-lowerlip-volume-incr": .1, "mouth-cupidsbow-incr": .2, "mouth-angles-down": .08},
}
SIDED = {
    "cheek": {"cheek-bones-incr": .35, "cheek-volume-decr": .35, "cheek-inner-decr": .2},
    "eyes": {"eye-scale-decr": .1, "eye-height2-decr": .2, "eye-bag-incr": .2, "eye-eyefold-down": .15, "eye-push1-in": .2},
    "ears": {"ear-lobe-decr": .1, "ear-scale-decr": .08, "ear-rot-backward": .1},
}
for cat, items in SIDED.items():
    for name, w in items.items():
        FACE.setdefault(cat, {})
        FACE[cat]["l-" + name] = w
        FACE[cat]["r-" + name] = w * 0.93  # slight asymmetry
