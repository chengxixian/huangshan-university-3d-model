"""复算 2026 年 12 月 14 日率水校区实测路线对应的模型纵坡。"""

import argparse
import csv
import json
import math
import re
from pathlib import Path
from statistics import median


def read(path):
    rows = {}
    angle = math.radians(6)
    with path.open(encoding="utf-8-sig", newline="") as source:
        for r in csv.DictReader(source):
            if (not r["timestamp_iso"].startswith("2026-12-14")
                    or r["fix_quality"] == "ESTIMATED"
                    or float(r["h_acc_m"]) > 6 or float(r["v_acc_m"]) > 4):
                continue
            # 参照西侧大道与宿舍区两条横路，近似转入场景坐标轴。
            e, n = float(r["east_m"]), float(r["north_m"])
            x = e * math.cos(angle) + n * math.sin(angle) - 69
            z = 596 + 1.06 * (e * math.sin(angle) - n * math.cos(angle))
            rows[int(r["id"])] = (
                x, z, float(r["fused_msl_alt_m"]), float(r["baro_alt_m"])
            )
    return rows


def fit(rows):
    def grade(start, end, axis, field=2):
        # 编号对应原始测区文件中的连续室外路段，剔除短距离点对。
        leg = [rows[i] for i in range(start, end + 1) if i in rows]
        slopes = [
            (b[field] - a[field]) / (b[axis] - a[axis])
            for i, a in enumerate(leg) for b in leg[i + 1:]
            if abs(b[axis] - a[axis]) > 12
        ]
        if not slopes:
            raise ValueError(f"路段 {start}–{end} 缺少有效点对，请检查测区和编号")
        return median(slopes)

    uphill = grade(210, 298, 0)
    south = grade(466, 608, 0)
    # 西侧纵路等路段使用气压高程，减小定位重校造成的突跳。
    west = grade(798, 1092, 1, 3)
    spur = grade(1095, 1169, 0, 3)
    hill = grade(767, 786, 0, 3)

    # 以原模型西侧球场路口为基准。缓坡控制点和外推长度按现有路网设定。
    court = 2.86
    sw = court + west * (567 - 407)
    gate = sw + spur * 99
    se = gate + south * 205
    ne = court + 0.24 + uphill * 110
    north = court - west * 281
    roads = {
        "west": [[126, north], [407, court], [567, sw]],
        "upper": [[-137, court], [-42, court + 0.10], [58, court + 0.24], [168, ne]],
        "lower": [[-137, sw], [-38, gate], [167, se]],
        "entry": [[567, gate], [610, gate + grade(624, 640, 1) * 43]],
        "hill": [[-137, north], [-64, north + hill * 73]],
    }
    return {name: [[x, round(y, 3)] for x, y in knots] for name, knots in roads.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey", type=Path, help="测区_1211_0110_1.csv")
    parser.add_argument("--check", type=Path, help="与指定 HTML 中的 campusGrade 比对")
    args = parser.parse_args()
    profiles = fit(read(args.survey))
    if args.check:
        match = re.search(r"const campusGrade\s*=\s*([^;]+);", args.check.read_text("utf8"))
        if not match or json.loads(match[1]) != profiles:
            parser.error("页面的道路控制点缺失或与复算结果不符")
    print(json.dumps(profiles, ensure_ascii=False))
