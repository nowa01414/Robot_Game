# UE初回読み込みの自動判定 v0.1（2026-12-27）
# 読み込んだ Launcher / ShoulderShield_L / Head の向き・左右・原点・大きさを、FBXの実測値と比べる。
# 使い方: UEエディタの「ツール > Pythonスクリプトを実行」でこのファイルを選ぶ。結果は出力ログに出る。
import itertools
import unreal

FOLDER = "/Game/Mech04B/ImportTest"  # 3点を読み込んだフォルダ
PLACE = True    # True: 今開いているレベルに3点を組み付け位置で並べる（保存はしない）
TOL = 0.5       # 許す誤差（cm）

# 正解（UE座標・cm）。FBXの頂点を実測し、UE = (x, -y, z) で変換した値。origin は parts.json の world_origin_ue_cm
EXPECT = {
    "Launcher": {"min": (-37.54, -3.0, -66.9), "max": (40.9, 80.0, 41.5), "origin": (-29.0, 119.0, 386.574)},
    "ShoulderShield_L": {"min": (-41.0, -74.67, -70.47), "max": (41.0, 3.0, 28.5), "origin": (-29.0, -119.0, 386.574)},
    "Head": {"min": (-24.0, -20.5, 2.0), "max": (26.0, 20.5, 100.06), "origin": (-32.0, 0.0, 426.574)},
}
SOCKETS = {"LauncherMuzzle_%d" % (i + 1): (17.5, (25.5, 42.0, 58.5)[i % 3], 20.7 if i < 3 else 3.0) for i in range(6)}


def near(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def transforms():
    """軸の入れ替え・反転・倍率の全組み合わせ。先頭が「変換なし＝正しい」。"""
    for scale in (1.0, 0.01, 100.0):
        for order in itertools.permutations(range(3)):
            for sign in itertools.product((1, -1), repeat=3):
                yield order, sign, scale


def apply(tf, lo, hi):
    order, sign, scale = tf
    a = [lo[order[i]] * sign[i] * scale for i in range(3)]
    b = [hi[order[i]] * sign[i] * scale for i in range(3)]
    return [min(p) for p in zip(a, b)], [max(p) for p in zip(a, b)]


def describe(tf):
    order, sign, scale = tf
    inv = sum(order[i] > order[j] for i in range(3) for j in range(i + 1, 3))
    mirrored = (-1) ** inv * sign[0] * sign[1] * sign[2] < 0
    text = ", ".join("%s=%s%s" % ("XYZ"[i], "-" if sign[i] < 0 else "+", "XYZ"[order[i]]) for i in range(3))
    return "読込後の軸 ← 正解の軸 [%s]  倍率 %g  %s" % (text, scale, "左右反転あり" if mirrored else "回転のみ")


def find_meshes():
    found = {}
    for path in unreal.EditorAssetLibrary.list_assets(FOLDER, recursive=True, include_folder=False):
        asset = unreal.EditorAssetLibrary.load_asset(path)
        if isinstance(asset, unreal.StaticMesh):
            name = asset.get_name()
            for part in EXPECT:
                if name in (part, "SM_" + part):
                    found[part] = asset
    return found


def main():
    log, warn = unreal.log, unreal.log_warning
    log("===== UE初回読み込みの判定 =====")
    meshes = find_meshes()
    missing = [p for p in EXPECT if p not in meshes]
    if missing:
        warn("判定できません。%s に見つからない部品: %s" % (FOLDER, ", ".join(missing)))
        return "MISSING"

    common = None
    for part, exp in EXPECT.items():
        box = meshes[part].get_bounding_box()
        lo, hi = (box.min.x, box.min.y, box.min.z), (box.max.x, box.max.y, box.max.z)
        ok = near(lo, exp["min"], TOL) and near(hi, exp["max"], TOL)
        log("%s %s" % ("OK" if ok else "NG", part))
        log("   実測 min (%.2f, %.2f, %.2f) max (%.2f, %.2f, %.2f)" % (lo + hi))
        log("   正解 min (%.2f, %.2f, %.2f) max (%.2f, %.2f, %.2f)" % (exp["min"] + exp["max"]))
        fits = set()
        for tf in transforms():
            a, b = apply(tf, exp["min"], exp["max"])
            tol = max(TOL * tf[2], 0.02)
            if near(lo, a, tol) and near(hi, b, tol):
                fits.add(tf)
        common = fits if common is None else common & fits

    good = ((0, 1, 2), (1, 1, 1), 1.0)
    if common == {good}:
        result = "PASS"
        log("判定: 合格。向き・左右・原点・大きさは正解と一致")
    elif common:
        result = "FAIL"
        warn("判定: 不合格。3点に共通するずれがあります")
        for tf in sorted(common):
            warn("   " + describe(tf))
    else:
        result = "FAIL"
        warn("判定: 不合格。3点に共通する説明がつきません。原点のずれ、または読み込み設定の不一致を疑ってください")

    launcher = meshes["Launcher"]
    for name, want in SOCKETS.items():
        socket = launcher.find_socket(name)
        if not socket:
            warn("ソケット %s: なし（座標系の合否には含めない）" % name)
            continue
        loc = socket.get_editor_property("relative_location")
        got = (loc.x, loc.y, loc.z)
        (log if near(got, want, TOL) else warn)("ソケット %s: %s 実測 (%.1f, %.1f, %.1f) 正解 (%.1f, %.1f, %.1f)" % ((name, "OK" if near(got, want, TOL) else "NG") + got + want))

    if PLACE:
        actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        for part, exp in EXPECT.items():
            actor = actors.spawn_actor_from_object(meshes[part], unreal.Vector(*exp["origin"]), unreal.Rotator(0.0, 0.0, 0.0))
            actor.set_actor_label("IMPORTTEST_" + part)
        log("レベルに IMPORTTEST_ の3点を並べました。見終わったら消してください")
    return result


RESULT = main()
