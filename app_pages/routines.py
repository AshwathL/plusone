import streamlit as st

from plusone import picker, seed, store, ui

settings = store.get_settings()
units = ui.get_units(settings)
routines = store.list_routines()
library = store.list_exercises()
lib_by_id = library.set_index("id")


# --- callbacks -------------------------------------------------------------- #
def create_routine() -> None:
    try:
        rid = store.create_routine(st.session_state.new_routine_name)
    except ValueError as e:
        st.toast(str(e), icon=":material/error:")
        return
    st.session_state.sel_routine = rid
    st.session_state.new_routine_name = ""
    st.toast("Routine created. Add exercises below.", icon=":material/check:")


def add_template(name: str) -> None:
    ids = store.apply_template(name)
    st.session_state.sel_routine = ids[0]
    st.toast(f"Added {len(ids)} routines.", icon=":material/check:")


def add_exercise(rid: int) -> None:
    try:
        ex_id = picker.resolve("add", units)
    except ValueError as e:
        st.toast(str(e), icon=":material/error:")
        return
    lo, hi = int(st.session_state.add_lo), int(st.session_state.add_hi)
    store.add_to_routine(rid, ex_id, int(st.session_state.add_sets), lo, max(lo, hi), int(st.session_state.add_rest))
    picker.reset("add")


def save_edit(row_id: int, exercise_id: int) -> None:
    lo, hi = int(st.session_state[f"e_lo_{row_id}"]), int(st.session_state[f"e_hi_{row_id}"])
    try:
        store.update_routine_exercise(row_id, int(st.session_state[f"e_sets_{row_id}"]), lo, hi, int(st.session_state[f"e_rest_{row_id}"]))
    except ValueError as e:
        st.toast(str(e), icon=":material/error:")
        return
    store.set_exercise_increment(exercise_id, units.to_kg(float(st.session_state[f"e_step_{row_id}"])))
    st.toast("Saved.", icon=":material/check:")


def rename(rid: int) -> None:
    try:
        store.rename_routine(rid, st.session_state[f"rn_{rid}"])
    except ValueError as e:
        st.toast(str(e), icon=":material/error:")


def duplicate(rid: int) -> None:
    st.session_state.sel_routine = store.duplicate_routine(rid)


@st.dialog("Delete this routine?")
def confirm_delete(rid: int, name: str) -> None:
    st.write(f"**{name}** will be removed. Your logged workout history is kept.")
    with st.container(horizontal=True):
        if st.button("Delete", type="primary", icon=":material/delete:"):
            store.delete_routine(rid)
            st.session_state.pop("sel_routine", None)
            st.rerun()
        if st.button("Cancel"):
            st.rerun()


def save_exercise(ex_id: int) -> None:
    s = st.session_state
    try:
        store.update_exercise(ex_id, s[f"lx_name_{ex_id}"], s[f"lx_muscle_{ex_id}"], s[f"lx_equip_{ex_id}"], units.to_kg(float(s[f"lx_step_{ex_id}"])))
    except ValueError as e:
        st.toast(str(e), icon=":material/error:")
        return
    st.toast("Exercise saved.", icon=":material/check:")


def remove_exercise(ex_id: int) -> None:
    try:
        store.delete_exercise(ex_id)
    except ValueError as e:
        st.toast(str(e), icon=":material/error:")
        return
    st.session_state.lib_pick = None
    st.toast("Exercise deleted.", icon=":material/check:")


def library_editor() -> None:
    with st.expander("Edit the exercise library", icon=":material/edit_note:"):
        by_id = store.list_exercises().set_index("id")
        ex_id = st.selectbox("Exercise to edit", by_id.index.tolist(), index=None, key="lib_pick", placeholder="Search…",
                             format_func=lambda i: by_id.loc[i, "name"])
        if ex_id is None:
            return
        row = by_id.loc[ex_id]
        muscles = seed.MUSCLES if row["muscle"] in seed.MUSCLES else [*seed.MUSCLES, row["muscle"]]
        gear = seed.EQUIPMENT if row["equipment"] in seed.EQUIPMENT else [*seed.EQUIPMENT, row["equipment"]]
        st.text_input("Name", row["name"], key=f"lx_name_{ex_id}")
        a, b = st.columns(2, wrap=False)
        a.selectbox("Muscle group", muscles, index=muscles.index(row["muscle"]), key=f"lx_muscle_{ex_id}")
        b.selectbox("Equipment", gear, index=gear.index(row["equipment"]), key=f"lx_equip_{ex_id}")
        st.number_input(f"Smallest weight jump ({units.label})", 0.25, 50.0, max(round(units.disp(row["increment_kg"]), 2), 0.25), step=0.25, key=f"lx_step_{ex_id}")
        st.button("Save exercise", type="primary", icon=":material/save:", key="lx_save", on_click=save_exercise, args=(int(ex_id),))
        st.button("Delete exercise", type="tertiary", icon=":material/delete:", key="lx_delete", on_click=remove_exercise, args=(int(ex_id),))


# --- top actions ------------------------------------------------------------ #
with st.container(horizontal=True):
    with st.popover("New routine", icon=":material/add:"):
        st.text_input("Routine name", key="new_routine_name", placeholder="e.g. Upper A")
        st.button("Create routine", type="primary", icon=":material/check:", on_click=create_routine, key="create_routine_btn")
    with st.popover("Starter plans", icon=":material/auto_awesome:"):
        for name, tpl in seed.TEMPLATES.items():
            st.markdown(f"**{name}**")
            st.caption(tpl["blurb"])
            st.button("Add this plan", key=f"tpl_{name}", icon=":material/add:", on_click=add_template, args=(name,))

if routines.empty:
    st.info("No routines yet. Create one, or add a starter plan and tweak it.", icon=":material/info:", title="Start here")
    library_editor()
    st.stop()

ids = routines["id"].astype(int).tolist()
if st.session_state.get("sel_routine") not in ids:
    st.session_state.sel_routine = ids[0]
names = dict(zip(routines["id"].astype(int), routines["name"], strict=True))

rid = st.segmented_control(
    "Routine", ids, format_func=lambda i: names[i], key="sel_routine", required=True, wrap=True,
)
rid = int(rid or ids[0])
pos = ids.index(rid)

with st.container(horizontal=True, vertical_alignment="center"):
    st.markdown(f"### {names[rid]}")
    st.space("stretch")
    with st.popover("Manage", icon=":material/tune:"):
        st.text_input("Rename", value=names[rid], key=f"rn_{rid}")
        st.button("Save name", key=f"rn_btn_{rid}", icon=":material/check:", on_click=rename, args=(rid,))
        with st.container(horizontal=True):
            st.button("Move earlier", key=f"mvl_{rid}", icon=":material/arrow_back:", disabled=pos == 0, on_click=store.move_routine, args=(rid, -1))
            st.button("Move later", key=f"mvr_{rid}", icon=":material/arrow_forward:", disabled=pos == len(ids) - 1, on_click=store.move_routine, args=(rid, 1))
        st.button("Duplicate", key=f"dup_{rid}", icon=":material/content_copy:", on_click=duplicate, args=(rid,))
        if st.button("Delete routine", key=f"del_{rid}", icon=":material/delete:"):
            confirm_delete(rid, names[rid])

# --- exercises in this routine --------------------------------------------- #
rex = store.routine_exercises(rid)
if rex.empty:
    st.caption("No exercises yet. Add the first one below.")
for i, r in enumerate(rex.itertuples()):
    with st.container(border=True):
        st.markdown(f"**{i + 1}. {r.name}**")
        st.caption(f"{r.muscle} · {r.equipment} · {r.sets} × {r.rep_min}–{r.rep_max} reps · rest {r.rest_sec}s · jump {units.num(r.increment_kg)} {units.label}")
        with st.container(horizontal=True, vertical_alignment="center"):
            st.button("", key=f"up_{r.id}", icon=":material/arrow_upward:", disabled=i == 0, on_click=store.move_routine_exercise, args=(int(r.id), rid, -1))
            st.button("", key=f"dn_{r.id}", icon=":material/arrow_downward:", disabled=i == len(rex) - 1, on_click=store.move_routine_exercise, args=(int(r.id), rid, 1))
            with st.popover("Edit", icon=":material/edit:"):
                a, b = st.columns(2, wrap=False)
                a.number_input("Sets", 1, 10, int(r.sets), key=f"e_sets_{r.id}")
                b.number_input("Rest (s)", 0, 600, int(r.rest_sec), step=15, key=f"e_rest_{r.id}")
                c, d = st.columns(2, wrap=False)
                c.number_input("Min reps", 1, 50, int(r.rep_min), key=f"e_lo_{r.id}")
                d.number_input("Max reps", 1, 50, int(r.rep_max), key=f"e_hi_{r.id}")
                st.number_input(
                    f"Smallest weight jump ({units.label})", 0.25, 50.0, round(units.disp(r.increment_kg), 2),
                    step=0.25, key=f"e_step_{r.id}", help="When you hit the top of the rep range on every set, PlusOne suggests adding this much.",
                )
                st.button("Save", key=f"save_{r.id}", type="primary", icon=":material/check:", on_click=save_edit, args=(int(r.id), int(r.exercise_id)))
            st.button("", key=f"rm_{r.id}", icon=":material/delete:", type="tertiary", on_click=store.remove_routine_exercise, args=(int(r.id),))

# --- add exercise ----------------------------------------------------------- #
with st.container(border=True):
    st.markdown("**Add exercise**")
    picker.render("add", units)
    a, b = st.columns(2, wrap=False)
    a.number_input("Sets", 1, 10, 3, key="add_sets")
    b.number_input("Rest (s)", 0, 600, int(settings["rest_default"]), step=15, key="add_rest")
    c, d = st.columns(2, wrap=False)
    c.number_input("Min reps", 1, 50, 8, key="add_lo")
    d.number_input("Max reps", 1, 50, 12, key="add_hi")
    st.button(
        "Add to routine", type="primary", icon=":material/add:", key="add_btn", width="stretch",
        on_click=add_exercise, args=(rid,), disabled=not picker.is_ready("add"),
    )

library_editor()
