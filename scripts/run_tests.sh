#!/usr/bin/env bash
# Re-run the three evaluation scenarios from their planner specs (cached assets, judge on).
set -u
cd "$(dirname "$0")/.."
S2=$(ls -td outputs/*_t2_robot_kick_full | head -1)/scene_spec.json
run() { .venv/bin/python -m src.main --spec "$1" --allow-billable --judge --no-kaggle --name "$2" > "outputs/$2.log" 2>&1; echo "$2 exit=$?"; }
run outputs/m2_planner/test1_spec.json t1_ball_cube_final
run "$S2" t2_robot_kick_final
run outputs/m2_planner/test3_spec.json t3_chair_table_final
S4=$(ls -td outputs/*_t4_bounce_spin_full | head -1)/scene_spec.json
run "$S4" t4_bounce_spin_final
