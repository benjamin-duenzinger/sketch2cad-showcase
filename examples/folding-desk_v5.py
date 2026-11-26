import cadquery as cq
import math

# ---------------------------------------------------------------------------
# COLLAPSIBLE WALL DESK WITH SCREEN CABINET  (rev: cabinet door hinges added)
#
# (a) Functional requirements -> how they are met
#  1. Lower part is a foldable desk.
#     - An 18 mm plywood top hangs on a steel piano hinge. The hinge sits on a
#       40 mm HINGE RAIL screwed to the wall backplate.
#     - The rail moves the desk hinge axis 65 mm off the wall, so the folded
#       desk hangs IN FRONT of the folded brackets (folded bracket depth is
#       40 mm).
#     - Each FOLDING BRACKET is:
#       * a fixed wall LEG (20x20 steel tube) with a hinge clevis (two cheeks
#         + an 8 mm pin);
#       * a hinged ARM (20x20 tube) with a tongue that turns on that pin;
#       * a two-link knee BRACE (5 mm flat bar) that folds flat beside the
#         bracket.
#     - Fold sequence: pull back the barrel bolts, slide the lock sleeves
#       off the knees, swing the arm frame down, then lower the desk.
#  1b. Stabilisation:
#     - Lock sleeves sit over the over-centre knees.
#     - An arm cross-tie joins the arm tips; a leg tie rail joins the leg
#       bottoms.
#     - Barrel bolts lock the desk to the arms.
#     - Two locking folding stays run from the desk to the backplate.
#  2. Desk top is 800 x 500 mm: room for a 15" laptop + keyboard + mouse, or
#     pen and paper.
#  3. The screen cabinet's inside space is 600 x 380 x 90 mm (24" monitor on
#     VESA 100).
#  4. Cabinet door: hinged on the left, with a pull knob, shown open.
#     NEW: two steel butt hinges (60 mm tall, 2 mm leaves, 8 mm knuckle with
#     pin). The cabinet leaf is screwed to the front edge of the left side
#     panel; the door leaf is screwed to the inner face of the door.
#  5. Wood + easily available metal parts (tube, flat bar, pins, piano
#     hinge, butt hinges, barrel bolts, stays).
#
# (b) Assumptions
#  - Wall at y = 0, +y toward the user, z = 0 is the floor. Desk surface at
#    740 mm.
#  - Brackets sit outboard of the 600 mm backplate at x = +/-340.
#  - Everything is shown in the open, locked position. Pins have 0.3 mm
#    radial clearance.
#  - The door hinge knuckle sits 0.5 mm off the front-left cabinet corner
#    (inside the opened door) so nothing intersects. The door is still drawn
#    rotated about the corner; the difference is negligible for the
#    open-position display.
# ---------------------------------------------------------------------------

# ---------------- parameters ----------------
t_wood = 18.0

# desk
desk_w = 800.0
desk_d = 500.0
desk_top_z = 740.0
desk_edge_r = 3.0

# wall cleat / backplate
cleat_w = 600.0
cleat_t = 20.0
cleat_h = 260.0

# hinge rail (spacer so the desk folds in front of the folded brackets)
rail_t = 40.0
rail_h = 60.0

# piano hinge
hinge_len = 560.0
hinge_r = 4.0
hinge_leaf_t = 2.0
hinge_leaf_h = 28.0
hinge_embed = 1.0

# folding brackets
br_bar = 20.0
br_x = 340.0
br_arm_len = 430.0
br_leg_bottom_z = 400.0
cheek_t = 4.0
tongue_w = 11.0
arm_start_y = 42.0
pin_r = 4.0
pin_clear = 0.3
# brace
brace_low_dz = 40.0
brace_up_y = 280.0
brace_w = 16.0
brace_t = 5.0
brace_gap = 1.0
brace_knee_off = 2.0
brace_stud_l = 13.0
sleeve_l = 34.0
sleeve_w = 24.0
# frame ties
tie_y = 310.0

# arm lock (barrel bolt into keeper hole in bracket arm)
lock_y = 380.0
lock_hole_r = 4.5
lock_pin_r = 3.5
lock_pin_engage = 15.0
lock_gap = 2.0
lock_house_l = 50.0
lock_house_w = 30.0
lock_house_h = 20.0
lock_knob_r = 5.0
lock_knob_l = 12.0

# stabilisation stays (locking folding stays)
st_x = 200.0
st_plate_t = 3.0
st_plate_w = 40.0
st_plate_l = 60.0
st_link_w = 14.0
st_link_t = 4.0
st_pivot_off = 8.0
st_wall_z = 540.0
st_desk_y = 260.0
st_overcentre = 3.0
st_pin_r = 3.0
st_knee_r = 6.0

# screen cabinet
in_w, in_h, in_d = 600.0, 380.0, 90.0
cab_w = in_w + 2 * t_wood
cab_h = in_h + 2 * t_wood
cab_d = in_d + t_wood
cab_bottom_z = 1000.0

# monitor (reference) + VESA plate
mon_w, mon_h, mon_t = 540.0, 325.0, 45.0
vesa = 100.0
vesa_t = 7.0
knob_r = 12.0
knob_l = 20.0

# cabinet door butt hinges
dh_h = 60.0            # hinge height
dh_knuckle_r = 4.0     # knuckle radius
dh_pin_r = 1.5         # pin radius
dh_pin_ext = 2.0       # pin head protrusion top/bottom
dh_leaf_t = 2.0        # leaf thickness
dh_door_leaf_w = 40.0  # door leaf reach (along door)
dh_off = 0.5           # knuckle clearance from cabinet corner
dh_inset = 50.0        # distance from cabinet top/bottom to hinge

# ---------------- derived ----------------
desk_bot_z = desk_top_z - t_wood
hinge_z = desk_bot_z - hinge_r
rail_front = cleat_t + rail_t
hinge_y = rail_front + hinge_leaf_t + hinge_r - hinge_embed
desk_gap_wall = hinge_y + 5.0
cleat_top_z = hinge_z + 2.0
lock_z = desk_bot_z - br_bar / 2
hw = br_bar / 2
piv = (br_bar + hw, desk_bot_z - hw)
p_bl = (hw, br_leg_bottom_z + brace_low_dz)
p_bu = (brace_up_y, desk_bot_z - hw)


# ---------------- helpers ----------------
def yz_disc(p, r, x0, L):
    return (cq.Workplane("YZ").moveTo(*p).circle(r).extrude(L)
            .translate((x0, 0, 0)))


def xyz_box(x0, x1, y0, y1, z0, z1):
    return (cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False)
            .translate((x0, y0, z0)))


def link(p1, p2, w, x0, t):
    """Flat bar link with rounded ends between YZ points p1 and p2."""
    dy, dz = p2[0] - p1[0], p2[1] - p1[1]
    L = math.hypot(dy, dz)
    ny, nz = -dz / L * w / 2, dy / L * w / 2
    pts = [(p1[0] + ny, p1[1] + nz), (p2[0] + ny, p2[1] + nz),
           (p2[0] - ny, p2[1] - nz), (p1[0] - ny, p1[1] - nz)]
    body = cq.Workplane("YZ").polyline(pts).close().extrude(t)
    for p in (p1, p2):
        body = body.union(cq.Workplane("YZ").moveTo(*p).circle(w / 2).extrude(t))
    return body.translate((x0, 0, 0))


def knee_point(pa, pb, off):
    dy, dz = pb[0] - pa[0], pb[1] - pa[1]
    L = math.hypot(dy, dz)
    return ((pa[0] + pb[0]) / 2 - dz / L * off,
            (pa[1] + pb[1]) / 2 + dy / L * off), (dy / L, dz / L)


# ---------------- desk top ----------------
desk = (cq.Workplane("XY")
        .box(desk_w, desk_d, t_wood, centered=(True, False, False))
        .edges(">Z").fillet(desk_edge_r))

# ---------------- wall cleat / backplate + hinge rail ----------------
cleat = cq.Workplane("XY").box(cleat_w, cleat_t, cleat_h,
                               centered=(True, False, False))
hinge_rail = xyz_box(-cleat_w / 2, cleat_w / 2, cleat_t, rail_front,
                     cleat_top_z - rail_h, cleat_top_z)

# ---------------- piano hinge ----------------
leaf = (cq.Workplane("XY")
        .box(hinge_len, hinge_leaf_t, hinge_leaf_h, centered=(True, False, False))
        .translate((0, rail_front, hinge_z - hinge_leaf_h)))
knuckle = (cq.Workplane("YZ").center(hinge_y, hinge_z).circle(hinge_r)
           .extrude(hinge_len).translate((-hinge_len / 2, 0, 0)))
desk_leaf = (cq.Workplane("XY")
             .box(hinge_len, hinge_leaf_h, hinge_leaf_t,
                  centered=(True, False, False))
             .translate((0, hinge_y, desk_bot_z - hinge_leaf_t)))
hinge = leaf.union(knuckle).union(desk_leaf)

# ---------------- folding bracket (right side, local x centred on bracket) --
br_leg = xyz_box(-hw, hw, 0, br_bar, br_leg_bottom_z, desk_bot_z)
for cx0 in (-hw, hw - cheek_t):
    cheek = (xyz_box(cx0, cx0 + cheek_t, br_bar - 1, piv[0],
                     desk_bot_z - br_bar, desk_bot_z)
             .union(yz_disc(piv, hw, cx0, cheek_t)))
    br_leg = br_leg.union(cheek)
br_leg = (br_leg.union(yz_disc(piv, pin_r, -hw - 0.5, br_bar + 1))
          .union(yz_disc(p_bl, pin_r, hw - 1, brace_stud_l)))

br_arm = xyz_box(-hw, hw, arm_start_y, br_arm_len, desk_bot_z - br_bar, desk_bot_z)
tongue = (xyz_box(-tongue_w / 2, tongue_w / 2, piv[0], arm_start_y + 1,
                  desk_bot_z - br_bar + 0.5, desk_bot_z)
          .union(yz_disc(piv, hw - 0.5, -tongue_w / 2, tongue_w)))
br_arm = (br_arm.union(tongue)
          .cut(yz_disc(piv, pin_r + pin_clear, -hw - 1, br_bar + 2))
          .cut(yz_disc((lock_y, lock_z), lock_hole_r, -hw - 1, br_bar + 2))
          .union(yz_disc(p_bu, pin_r, hw - 1, brace_stud_l)))

p_bk, u_b = knee_point(p_bl, p_bu, brace_knee_off)
bx0 = hw + brace_gap
br_lower = link(p_bl, p_bk, brace_w, bx0, brace_t)
br_upper = link(p_bk, p_bu, brace_w, bx0 + brace_t, brace_t)
br_knee_pin = yz_disc(p_bk, pin_r, bx0, 2 * brace_t)
br_sleeve = link((p_bk[0] - u_b[0] * sleeve_l / 2, p_bk[1] - u_b[1] * sleeve_l / 2),
                 (p_bk[0] + u_b[0] * sleeve_l / 2, p_bk[1] + u_b[1] * sleeve_l / 2),
                 sleeve_w, hw + 0.5, 2 * brace_t + 1)
br_brace = (br_lower.union(br_upper).union(br_knee_pin).union(br_sleeve)
            .cut(yz_disc(p_bl, pin_r + pin_clear, hw, brace_stud_l + 2))
            .cut(yz_disc(p_bu, pin_r + pin_clear, hw, brace_stud_l + 2)))

br_leg_l = br_leg.mirror("YZ")
br_arm_l = br_arm.mirror("YZ")
br_brace_l = br_brace.mirror("YZ")

arm_cross_tie = xyz_box(-(br_x - hw), br_x - hw, tie_y - hw, tie_y + hw,
                        desk_bot_z - br_bar, desk_bot_z)
leg_tie_rail = xyz_box(-(br_x - hw), br_x - hw, 0, br_bar,
                       br_leg_bottom_z, br_leg_bottom_z + br_bar)

# ---------------- barrel bolt lock ----------------
lock_house = (cq.Workplane("XY")
              .box(lock_house_l, lock_house_w, lock_house_h)
              .translate((-lock_gap - lock_house_l / 2, 0, 0)))
lock_pin = (cq.Workplane("YZ").circle(lock_pin_r)
            .extrude(lock_gap + lock_pin_engage + 5.0)
            .translate((-lock_gap - 5.0, 0, 0)))
lock_knob = (cq.Workplane("XY").circle(lock_knob_r).extrude(-lock_knob_l)
             .translate((-lock_gap - lock_house_l / 2, 0, -lock_house_h / 2)))
lock = lock_house.union(lock_pin).union(lock_knob)


# ---------------- stabilisation stay (locking folding stay) ---------------
def pin(p, r, half):
    return (cq.Workplane("YZ").moveTo(*p).circle(r).extrude(2 * half)
            .translate((-half, 0, 0)))


wall_face_y = cleat_t + st_plate_t
desk_face_z = desk_bot_z - st_plate_t
p_wall = (wall_face_y + st_pivot_off, st_wall_z)
p_desk = (st_desk_y, desk_face_z - st_pivot_off)
p_knee, (ud, uz) = knee_point(p_wall, p_desk, st_overcentre)

st_wall_plate = (cq.Workplane("XY")
                 .box(st_plate_w, st_plate_t, st_plate_l)
                 .translate((0, cleat_t + st_plate_t / 2, st_wall_z)))
st_wall_lug = (cq.Workplane("XY")
               .box(st_link_t, st_pivot_off + 2, st_link_w)
               .translate((st_link_t / 2, wall_face_y + (st_pivot_off + 2) / 2 - 1,
                           st_wall_z)))
st_desk_plate = (cq.Workplane("XY")
                 .box(st_plate_w, st_plate_l, st_plate_t)
                 .translate((0, st_desk_y, desk_bot_z - st_plate_t / 2)))
st_desk_lug = (cq.Workplane("XY")
               .box(st_link_t, st_link_w, st_pivot_off + 2)
               .translate((-st_link_t / 2, st_desk_y,
                           desk_face_z - (st_pivot_off + 2) / 2 + 1)))
lower_link = link(p_wall, p_knee, st_link_w, -st_link_t, st_link_t)
upper_link = link(p_knee, p_desk, st_link_w, 0.0, st_link_t)
stop_tab = link((p_knee[0] - ud * 22, p_knee[1] - uz * 22),
                (p_knee[0] - ud * 8, p_knee[1] - uz * 8),
                st_link_w * 0.6, -st_link_t, st_link_t)
stay = (st_wall_plate.union(st_wall_lug).union(st_desk_plate).union(st_desk_lug)
        .union(lower_link).union(upper_link).union(stop_tab)
        .union(pin(p_wall, st_pin_r, st_link_t + 1))
        .union(pin(p_desk, st_pin_r, st_link_t + 1))
        .union(pin(p_knee, st_knee_r, st_link_t + 1)))

# ---------------- screen cabinet ----------------
cabinet = (cq.Workplane("XY")
           .box(cab_w, cab_d, cab_h, centered=(True, False, False))
           .cut(cq.Workplane("XY")
                .box(in_w, in_d + 1, in_h, centered=(True, False, False))
                .translate((0, t_wood, t_wood))))

# ---------------- cabinet door ----------------
door = cq.Workplane("XY").box(cab_w, t_wood, cab_h, centered=False)
knob = (cq.Workplane("XZ").center(cab_w - 36, cab_h / 2).circle(knob_r)
        .extrude(-knob_l).translate((0, t_wood, 0)))
door = door.union(knob)

# ---------------- cabinet door butt hinge ----------------
# Local frame: origin at the front-left outer corner of the cabinet
# (x = -cab_w/2, y = cab_d), z = hinge bottom. The open door lies at x <= 0,
# y >= 0; the cabinet side panel at 0 <= x <= t_wood, y <= 0.
dh_c = dh_off + dh_knuckle_r                       # knuckle centre (x and y)
dh_knuckle = (cq.Workplane("XY").center(dh_c, dh_c)
              .circle(dh_knuckle_r).extrude(dh_h))
dh_pin = (cq.Workplane("XY").center(dh_c, dh_c).circle(dh_pin_r)
          .extrude(dh_h + 2 * dh_pin_ext).translate((0, 0, -dh_pin_ext)))
# door leaf: on the inner face of the open door (x = 0..leaf_t)
dh_door_leaf = xyz_box(0, dh_leaf_t, dh_c, dh_c + dh_door_leaf_w, 0, dh_h)
# cabinet leaf: on the front edge of the left side panel (y = 0..leaf_t)
dh_cab_leaf = xyz_box(dh_c, t_wood - 1.0, 0, dh_leaf_t, 0, dh_h)
door_hinge = (dh_knuckle.union(dh_pin).union(dh_door_leaf).union(dh_cab_leaf))
# screw holes in the door leaf
door_hinge = door_hinge.cut(
    cq.Workplane("YZ")
    .pushPoints([(dh_c + dh_door_leaf_w * 0.45, dh_h * 0.25),
                 (dh_c + dh_door_leaf_w * 0.75, dh_h * 0.75)])
    .circle(1.75).extrude(dh_leaf_t + 2).translate((-1, 0, 0)))

dh_z_low = cab_bottom_z + dh_inset
dh_z_high = cab_bottom_z + cab_h - dh_inset - dh_h

# ---------------- VESA plate + monitor ----------------
vesa_plate = cq.Workplane("XY").box(vesa, vesa_t, vesa,
                                    centered=(True, False, False))
monitor = cq.Workplane("XY").box(mon_w, mon_t, mon_h,
                                 centered=(True, False, False))
mon_z = cab_bottom_z + t_wood + (in_h - mon_h) / 2
vesa_z = mon_z + mon_h / 2 - vesa / 2

# ---------------- assembly ----------------
wood = cq.Color(0.80, 0.62, 0.40)
wood_dark = cq.Color(0.65, 0.48, 0.30)
steel = cq.Color(0.55, 0.57, 0.60)
steel_light = cq.Color(0.70, 0.72, 0.75)
brass = cq.Color(0.78, 0.65, 0.30)
dark_steel = cq.Color(0.30, 0.32, 0.35)

result = cq.Assembly(name="collapsible_wall_desk")
result.add(desk, name="desk_top", color=wood,
           loc=cq.Location((0, desk_gap_wall, desk_bot_z)))
result.add(cleat, name="wall_cleat_backplate", color=wood_dark,
           loc=cq.Location((0, 0, cleat_top_z - cleat_h)))
result.add(hinge_rail, name="hinge_rail", color=wood_dark)
result.add(hinge, name="piano_hinge", color=steel)

result.add(br_leg, name="bracket_leg_right", color=steel,
           loc=cq.Location((br_x, 0, 0)))
result.add(br_arm, name="bracket_arm_right", color=steel_light,
           loc=cq.Location((br_x, 0, 0)))
result.add(br_brace, name="bracket_brace_right", color=dark_steel,
           loc=cq.Location((br_x, 0, 0)))
result.add(br_leg_l, name="bracket_leg_left", color=steel,
           loc=cq.Location((-br_x, 0, 0)))
result.add(br_arm_l, name="bracket_arm_left", color=steel_light,
           loc=cq.Location((-br_x, 0, 0)))
result.add(br_brace_l, name="bracket_brace_left", color=dark_steel,
           loc=cq.Location((-br_x, 0, 0)))
result.add(arm_cross_tie, name="arm_cross_tie", color=steel_light)
result.add(leg_tie_rail, name="leg_tie_rail", color=steel)

result.add(lock, name="desk_lock_right", color=brass,
           loc=cq.Location((br_x - br_bar / 2, lock_y, lock_z)))
result.add(lock, name="desk_lock_left", color=brass,
           loc=cq.Location((-br_x + br_bar / 2, lock_y, lock_z), (0, 0, 1), 180))
result.add(stay, name="stabilisation_hinge_left", color=dark_steel,
           loc=cq.Location((-st_x, 0, 0)))
result.add(stay, name="stabilisation_hinge_right", color=dark_steel,
           loc=cq.Location((st_x, 0, 0)))
result.add(cabinet, name="screen_cabinet", color=wood,
           loc=cq.Location((0, 0, cab_bottom_z)))
result.add(door, name="cabinet_door", color=wood_dark,
           loc=cq.Location((-cab_w / 2, cab_d, cab_bottom_z), (0, 0, 1), 90))
result.add(door_hinge, name="door_hinge_lower", color=brass,
           loc=cq.Location((-cab_w / 2, cab_d, dh_z_low)))
result.add(door_hinge, name="door_hinge_upper", color=brass,
           loc=cq.Location((-cab_w / 2, cab_d, dh_z_high)))
result.add(vesa_plate, name="vesa_plate", color=steel,
           loc=cq.Location((0, t_wood, vesa_z)))
result.add(monitor, name="monitor_24in_ref", color=cq.Color(0.1, 0.1, 0.12),
           loc=cq.Location((0, t_wood + vesa_t, mon_z)))
