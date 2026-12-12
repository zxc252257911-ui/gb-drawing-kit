# -*- coding: utf-8 -*-
"""
空间正交参考平面斜切三维建模与精确 B-Rep / STEP 解析求解器。

核心用途（车刀正交参考系斜切三维建模及角度变参计算）：
1. 严格依据 GB/T 12204-1990（金属切削基本术语）建立基面 Pr、切削平面 Ps、正交平面 Po、
   副切削平面 Ps' 与副正交平面 Po' 的空间正交坐标系，精确求解前刀面、主后刀面、副后刀面单位外法向量；
2. 对任意初始长方体/立方体毛坯执行三维半空间精确平面切割（Sutherland-Hodgman 凸多面体裁剪），
   直接得到零近似误差的多面体拓扑（顶点、棱边、面环）；
3. 基于散度定理与拓扑棱边直接求解刀体精确体积（mm³）、主/副切削刃长度（mm）与欧拉示性数检验；
4. 零外部 CAD 内核依赖写出标准 ISO 10303-21 STEP AP214 实体 B-Rep（MANIFOLD_SOLID_BREP），
   可直接被 SolidWorks / FreeCAD / OpenCASCADE 打开或用于工程图投影。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

import numpy as np


def _unit(v: Sequence[float] | np.ndarray) -> np.ndarray:
    arr = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(arr))
    if n < 1e-12:
        raise ValueError("零向量无法单位化")
    return arr / n


@dataclass(frozen=True)
class ToolAnglesSpec:
    """车刀正交平面参考系 6 个几何角度参数（单位：度）。"""

    kr_deg: float = 60.0            # 主偏角 κ_r
    kr_prime_deg: float = 15.0      # 副偏角 κ_r'
    alpha_o_deg: float = 6.0        # 正交后角 α_o
    gamma_o_deg: float = 10.0       # 正交前角 γ_o
    alpha_o_prime_deg: float = 8.0  # 副正交后角 α_o'
    lambda_s_deg: float = 5.0       # 刃倾角 λ_s


@dataclass
class ConvexPolyhedron:
    """三维凸多面体拓扑数据结构（面环顶点逆时针朝向外法向）。"""

    vertices: list[np.ndarray]
    faces: list[list[int]]
    face_normals: list[np.ndarray]
    face_labels: list[str]

    def euler_characteristic(self) -> tuple[int, int, int, int]:
        """返回 (V, E, F, V - E + F)，封闭单连通凸多面体恒为 2。"""
        edges = set()
        for f in self.faces:
            m = len(f)
            for i in range(m):
                a, b = f[i], f[(i + 1) % m]
                edges.add((min(a, b), max(a, b)))
        v = len(self.vertices)
        e = len(edges)
        f_cnt = len(self.faces)
        return v, e, f_cnt, v - e + f_cnt

    def volume(self) -> float:
        """基于散度定理精确计算封闭凸多面体体积（mm³）。"""
        vol6 = 0.0
        for f in self.faces:
            if len(f) < 3:
                continue
            p0 = self.vertices[f[0]]
            for i in range(1, len(f) - 1):
                p1 = self.vertices[f[i]]
                p2 = self.vertices[f[i + 1]]
                vol6 += float(np.dot(p0, np.cross(p1 - p0, p2 - p0)))
        return abs(vol6) / 6.0

    def edge_length_between_labels(self, label_a: str, label_b: str) -> float:
        """提取指定两个命名表面共享拓扑棱边的总欧氏长度（mm）。"""
        edges_a: dict[tuple[int, int], float] = {}
        edges_b: set[tuple[int, int]] = set()
        for f, lbl in zip(self.faces, self.face_labels):
            m = len(f)
            for i in range(m):
                u, v = f[i], f[(i + 1) % m]
                key = (min(u, v), max(u, v))
                if lbl == label_a:
                    edges_a[key] = float(np.linalg.norm(self.vertices[u] - self.vertices[v]))
                elif lbl == label_b:
                    edges_b.add(key)
        common = [edges_a[k] for k in edges_a if k in edges_b]
        return float(sum(common))


def make_box_polyhedron(
    lx: float = 20.0,
    ly: float = 20.0,
    lz: float = 20.0,
    origin: Sequence[float] = (0.0, 0.0, 0.0),
) -> ConvexPolyhedron:
    """构建初始长方体毛坯多面体 [ox, ox+lx] × [oy, oy+ly] × [oz, oz+lz]。"""
    ox, oy, oz = [float(v) for v in origin]
    verts = [
        np.array([ox, oy, oz], dtype=float),
        np.array([ox + lx, oy, oz], dtype=float),
        np.array([ox + lx, oy + ly, oz], dtype=float),
        np.array([ox, oy + ly, oz], dtype=float),
        np.array([ox, oy, oz + lz], dtype=float),
        np.array([ox + lx, oy, oz + lz], dtype=float),
        np.array([ox + lx, oy + ly, oz + lz], dtype=float),
        np.array([ox, oy + ly, oz + lz], dtype=float),
    ]
    faces = [
        [0, 3, 2, 1],  # z_min
        [4, 5, 6, 7],  # z_max
        [0, 1, 5, 4],  # y_min
        [2, 3, 7, 6],  # y_max
        [0, 4, 7, 3],  # x_min
        [1, 2, 6, 5],  # x_max
    ]
    normals = [
        np.array([0.0, 0.0, -1.0]),
        np.array([0.0, 0.0, 1.0]),
        np.array([0.0, -1.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([-1.0, 0.0, 0.0]),
        np.array([1.0, 0.0, 0.0]),
    ]
    labels = ["box_bottom", "box_top", "box_front", "box_back", "box_left", "box_right"]
    return ConvexPolyhedron(verts, faces, normals, labels)


def clip_convex_polyhedron(
    poly: ConvexPolyhedron,
    plane_point: Sequence[float] | np.ndarray,
    outward_normal: Sequence[float] | np.ndarray,
    cap_label: str = "cut_face",
    eps: float = 1e-9,
) -> ConvexPolyhedron:
    """
    用半空间 {x : (x - p0) · n <= 0} 精确裁剪凸多面体，并生成封闭截面。
    """
    p0 = np.asarray(plane_point, dtype=float)
    n_cut = _unit(outward_normal)

    dists = [float(np.dot(v - p0, n_cut)) for v in poly.vertices]
    if all(d <= eps for d in dists):
        return poly
    if all(d >= -eps for d in dists):
        raise ValueError(f"切割平面 '{cap_label}' 将整个实体完全切除，请检查刀尖坐标与法向量方向")

    new_verts: list[np.ndarray] = []
    vert_map: dict[int, int] = {}
    edge_inter_map: dict[tuple[int, int], int] = {}

    def get_kept_idx(old_i: int) -> int:
        if old_i not in vert_map:
            vert_map[old_i] = len(new_verts)
            new_verts.append(poly.vertices[old_i].copy())
        return vert_map[old_i]

    def get_inter_idx(i1: int, i2: int) -> int:
        key = (min(i1, i2), max(i1, i2))
        if key not in edge_inter_map:
            d1, d2 = dists[i1], dists[i2]
            t = d1 / (d1 - d2)
            pt = poly.vertices[i1] + t * (poly.vertices[i2] - poly.vertices[i1])
            edge_inter_map[key] = len(new_verts)
            new_verts.append(pt)
        return edge_inter_map[key]

    new_faces: list[list[int]] = []
    new_normals: list[np.ndarray] = []
    new_labels: list[str] = []
    cap_segments: list[tuple[int, int]] = []

    for f, fn, flbl in zip(poly.faces, poly.face_normals, poly.face_labels):
        m = len(f)
        clipped: list[int] = []
        inter_on_face: list[int] = []
        for idx in range(m):
            a = f[idx]
            b = f[(idx + 1) % m]
            da, db = dists[a], dists[b]
            a_in = da <= eps
            b_in = db <= eps
            if a_in:
                ia = get_kept_idx(a)
                if not clipped or clipped[-1] != ia:
                    clipped.append(ia)
                if abs(da) <= eps:
                    inter_on_face.append(ia)
            if (da > eps and db < -eps) or (da < -eps and db > eps):
                ip = get_inter_idx(a, b)
                if not clipped or clipped[-1] != ip:
                    clipped.append(ip)
                inter_on_face.append(ip)

        if len(clipped) > 1 and clipped[0] == clipped[-1]:
            clipped.pop()
        if len(clipped) >= 3:
            new_faces.append(clipped)
            new_normals.append(fn.copy())
            new_labels.append(flbl)

        # 去重截面边界线段（在裁剪面上的连续线段）
        uniq_inter: list[int] = []
        for vi in inter_on_face:
            if vi not in uniq_inter:
                uniq_inter.append(vi)
        if len(uniq_inter) == 2:
            cap_segments.append((uniq_inter[0], uniq_inter[1]))

    # 将无序截面线段串联并调整为与 n_cut 一致的逆时针绕向
    if cap_segments:
        adj: dict[int, list[int]] = {}
        for u, v in cap_segments:
            if u == v:
                continue
            adj.setdefault(u, []).append(v)
            adj.setdefault(v, []).append(u)
        if adj:
            start = next(iter(adj))
            cap_loop = [start]
            prev = None
            cur = start
            while True:
                nbrs = [x for x in adj.get(cur, []) if x != prev]
                if not nbrs:
                    break
                nxt = nbrs[0]
                if nxt == start:
                    break
                if nxt in cap_loop:
                    break
                cap_loop.append(nxt)
                prev, cur = cur, nxt
            if len(cap_loop) >= 3:
                # 检验截面环法向是否朝向 n_cut
                c0 = new_verts[cap_loop[0]]
                area_vec = np.zeros(3, dtype=float)
                for i in range(1, len(cap_loop) - 1):
                    area_vec += np.cross(new_verts[cap_loop[i]] - c0, new_verts[cap_loop[i + 1]] - c0)
                if float(np.dot(area_vec, n_cut)) < 0.0:
                    cap_loop.reverse()
                new_faces.append(cap_loop)
                new_normals.append(n_cut)
                new_labels.append(cap_label)

    # 清理未被引用的孤立顶点
    used = sorted({vi for f in new_faces for vi in f})
    remap = {old: new for new, old in enumerate(used)}
    compact_verts = [new_verts[i] for i in used]
    compact_faces = [[remap[vi] for vi in f] for f in new_faces]
    return ConvexPolyhedron(compact_verts, compact_faces, new_normals, new_labels)


def compute_tool_plane_normals(spec: ToolAnglesSpec) -> dict[str, np.ndarray]:
    """
    依据 GB/T 12204-1990 计算车刀正交参考系三大刀面（前刀面/主后刀面/副后刀面）的精确单位外法向。

    坐标系约定：
    - 基面 Pr 法向 k = (0, 0, 1)（向上）；
    - 进给方向 vf = (-1, 0, 0)（水平向左），刀尖位于前端突出角；
    - 主切削刃从刀尖向后右内侧伸展，副切削刃从刀尖向后左内侧伸展。
    """
    kr = math.radians(spec.kr_deg)
    kr_p = math.radians(spec.kr_prime_deg)
    ao = math.radians(spec.alpha_o_deg)
    go = math.radians(spec.gamma_o_deg)
    ao_p = math.radians(spec.alpha_o_prime_deg)
    ls = math.radians(spec.lambda_s_deg)

    k_vec = np.array([0.0, 0.0, 1.0])
    # 主切削刃在 Pr 投影方向（从刀尖向右上内侧）：与 vf=(-1,0,0) 成 180°-κ_r，与 +X 成 κ_r?
    # 图 3 中主偏角 κ_r 为主切削刃投影与进给方向向量(-1,0,0)在已加工表面侧的夹角 -> 即从刀尖向右上(cos(180-kr)? 若往右上斜，与左向夹角大于90°? 不，图3进给方向箭头朝左，角度在右斜边与向右延长线之间，故投影方向为 (cos(kr), sin(kr), 0)，或朝左上(-cos(kr), sin(kr), 0))
    # 取主切削刃在 Pr 上的投影方向（从刀尖伸入右后方）与 vf 方向一致侧夹角为 κ_r：
    # 设刀体占内部 y >= 0, 刀尖位于 (x_T, 0, z_T)，主切削刃在 Pr 上指向 (+cos(kr), +sin(kr), 0) 使与向右延线夹角 kr；
    # 对称等效地：设进给方向 vf = (-1, 0, 0)，当工件位于 y < 0 一侧时，已加工侧外法向沿 -Y/+X：
    # 为保持右手几何与图 3 一致：
    #   设工件切去侧在 -Y 侧，刀尖指向 -Y（底部最下尖角），则：
    #   - 主切削刃投影从刀尖向右上延伸（与 +X 轴即背离进给? 不，进给方向朝左 -X 时，主切削刃投影与进给方向夹角 kr 在右上角与水平线之间，其方向向量 ts = (cos(kr), sin(kr), 0) 与 (+1,0,0) 成 kr，而此时工件在主切削刃右下方，即外法向 ns = (sin(kr), -cos(kr), 0) 指向右下方余料）；
    #   - 副切削刃投影从刀尖向左上延伸（与 -X 轴成 kr'，方向向量 ts' = (-cos(kr'), sin(kr'), 0)，外法向 ns' = (-sin(kr'), -cos(kr'), 0) 指向左下方余料）。
    t_s = np.array([math.cos(kr), math.sin(kr), 0.0])
    n_s = np.array([math.sin(kr), -math.cos(kr), 0.0])  # 指向右下方待切除外侧

    # 主切削刃三维单位方向（从刀尖向右上；当 λ_s > 0 时刀尖为最高点，故沿 t_s 方向 z 分量为 -sin(λ_s)）
    e_major = _unit(math.cos(ls) * t_s - math.sin(ls) * k_vec)

    # 在主正交平面 Po（垂直于 e_major？严格国标：Po 垂直于切削刃在基面投影 t_s，即由 n_s 与 k_vec 张成；
    # 前角 γ_o 与后角 α_o 均在 Po 平面内测量！）
    # 前刀面包含主切削刃 e_major，且在 Po 内与 Pr (即 -n_s 方向) 成前角 γ_o：
    u_rake = _unit(-math.cos(go) * n_s - math.sin(go) * k_vec)
    n_rake = _unit(np.cross(u_rake, e_major))
    if np.dot(n_rake, k_vec) < 0:
        n_rake = -n_rake

    # 主后刀面包含主切削刃 e_major，且在 Po 内与 Ps (即 -k_vec 方向) 成后角 α_o：
    u_flank = _unit(-math.sin(ao) * n_s - math.cos(ao) * k_vec)
    n_major_flank = _unit(np.cross(e_major, u_flank))
    if np.dot(n_major_flank, n_s) < 0:
        n_major_flank = -n_major_flank

    # 副切削平面 Ps' 与副正交平面 Po'
    t_sp = np.array([-math.cos(kr_p), math.sin(kr_p), 0.0])
    n_sp = np.array([-math.sin(kr_p), -math.cos(kr_p), 0.0])  # 指向左下方待切除外侧
    # 副切削刃是前刀面与副切削平面 Ps' 的交线
    e_minor = _unit(np.cross(n_rake, n_sp))
    if np.dot(e_minor, t_sp) < 0:
        e_minor = -e_minor

    # 副后刀面包含副切削刃 e_minor，且在副正交平面 Po'（由 n_sp, k_vec 张成）内与 Ps' 成 α_o'
    u_minor_flank = _unit(-math.sin(ao_p) * n_sp - math.cos(ao_p) * k_vec)
    n_minor_flank = _unit(np.cross(u_minor_flank, e_minor))
    if np.dot(n_minor_flank, n_sp) < 0:
        n_minor_flank = -n_minor_flank

    return {
        "n_rake": n_rake,
        "n_major_flank": n_major_flank,
        "n_minor_flank": n_minor_flank,
        "e_major": e_major,
        "e_minor": e_minor,
        "n_s": n_s,
        "n_sp": n_sp,
        "t_s": t_s,
        "t_sp": t_sp,
    }


def verify_tool_angles(spec: ToolAnglesSpec, normals: dict[str, np.ndarray]) -> dict[str, float]:
    """反向验证生成平面的全部 6 个国标几何角度误差（度）。"""
    k_vec = np.array([0.0, 0.0, 1.0])
    n_rake = normals["n_rake"]
    n_mf = normals["n_major_flank"]
    n_sf = normals["n_minor_flank"]
    e_maj = normals["e_major"]
    e_min = normals["e_minor"]

    # Po 平面法向平行于 t_s；在 Po 内测量方向矢量（消去 t_s 分量）
    def proj_po(v: np.ndarray, t_axis: np.ndarray) -> np.ndarray:
        return _unit(v - float(np.dot(v, t_axis)) * t_axis)

    t_s = normals["t_s"]
    t_sp = normals["t_sp"]
    n_s = normals["n_s"]
    n_sp = normals["n_sp"]

    # κ_r, κ_r'
    kr_meas = math.degrees(math.acos(np.clip(float(np.dot(_unit([e_maj[0], e_maj[1], 0.0]), np.array([1.0, 0.0, 0.0]))), -1.0, 1.0)))
    krp_meas = math.degrees(math.acos(np.clip(float(np.dot(_unit([e_min[0], e_min[1], 0.0]), np.array([-1.0, 0.0, 0.0]))), -1.0, 1.0)))
    # λ_s（主切削刃向下倾角）
    ls_meas = math.degrees(math.asin(np.clip(-float(e_maj[2]), -1.0, 1.0)))
    # γ_o（前刀面法向在 Po 内投影与 Pr 法向 k_vec 的夹角）
    n_rake_po = proj_po(n_rake, t_s)
    go_meas = math.degrees(math.acos(np.clip(float(np.dot(n_rake_po, k_vec)), -1.0, 1.0)))
    # α_o（主后刀面法向在 Po 内投影与 Ps 法向 n_s 的夹角）
    n_mf_po = proj_po(n_mf, t_s)
    ao_meas = math.degrees(math.acos(np.clip(float(np.dot(n_mf_po, n_s)), -1.0, 1.0)))
    # α_o'（副后刀面法向在 Po' 内投影与 Ps' 法向 n_sp 的夹角）
    n_sf_pop = proj_po(n_sf, t_sp)
    aop_meas = math.degrees(math.acos(np.clip(float(np.dot(n_sf_pop, n_sp)), -1.0, 1.0)))

    return {
        "kr_err_deg": abs(kr_meas - spec.kr_deg),
        "kr_prime_err_deg": abs(krp_meas - spec.kr_prime_deg),
        "gamma_o_err_deg": abs(go_meas - spec.gamma_o_deg),
        "alpha_o_err_deg": abs(ao_meas - spec.alpha_o_deg),
        "alpha_o_prime_err_deg": abs(aop_meas - spec.alpha_o_prime_deg),
        "lambda_s_err_deg": abs(ls_meas - spec.lambda_s_deg),
        "major_edge_coplanarity": max(abs(float(np.dot(n_rake, e_maj))), abs(float(np.dot(n_mf, e_maj)))),
        "minor_edge_coplanarity": max(abs(float(np.dot(n_rake, e_min))), abs(float(np.dot(n_sf, e_min)))),
    }


def build_oblique_cutter_body(
    spec: ToolAnglesSpec,
    cube_size: tuple[float, float, float] = (20.0, 20.0, 20.0),
    tip_point: Sequence[float] | None = None,
) -> dict:
    """
    在给定尺寸长方体基础上按 6 个正交角度斜切生成车刀刀体，返回拓扑多面体与精确几何测量结果。

    默认原始长方体占 [0, Lx] × [0, Ly] × [0, Lz]，若未指定 tip_point，
    则取位于前端底棱与顶面交线位置的刀尖，保证主/副后刀面与前刀面全部汇交于刀尖且不切空后侧边界。
    """
    lx, ly, lz = [float(v) for v in cube_size]
    if tip_point is None:
        # 刀尖位于前端 y=0 顶棱，按 tan(κ_r) 协调主/副切削刃在顶面内的有效截交长度
        kr = math.radians(spec.kr_deg)
        x_tip = lx * math.sin(kr) / (math.sin(kr) + math.cos(kr))
        tip = np.array([x_tip, 0.0, lz], dtype=float)
    else:
        tip = np.array([float(v) for v in tip_point], dtype=float)

    normals = compute_tool_plane_normals(spec)
    angle_errs = verify_tool_angles(spec, normals)

    poly = make_box_polyhedron(lx, ly, lz, origin=(0.0, 0.0, 0.0))
    poly = clip_convex_polyhedron(poly, tip, normals["n_rake"], cap_label="rake_face")
    poly = clip_convex_polyhedron(poly, tip, normals["n_major_flank"], cap_label="major_flank")
    poly = clip_convex_polyhedron(poly, tip, normals["n_minor_flank"], cap_label="minor_flank")

    v, e, f, chi = poly.euler_characteristic()
    return {
        "spec": spec,
        "tip_point": tip.tolist(),
        "polyhedron": poly,
        "volume_mm3": poly.volume(),
        "major_edge_length_mm": poly.edge_length_between_labels("rake_face", "major_flank"),
        "minor_edge_length_mm": poly.edge_length_between_labels("rake_face", "minor_flank"),
        "topology": {"V": v, "E": e, "F": f, "euler": chi},
        "angle_verification": angle_errs,
    }


def export_polyhedron_step(poly: ConvexPolyhedron, step_path: str | Path, part_name: str = "CutterBody") -> Path:
    """
    零外部 CAD 内核依赖写出标准 ISO 10303-21 STEP AP214 平面实体 B-Rep（MANIFOLD_SOLID_BREP）。
    """
    out = Path(step_path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = []
    eid = 1

    def add(ent_str: str) -> int:
        nonlocal eid
        cur = eid
        lines.append(f"#{cur}={ent_str};")
        eid += 1
        return cur

    # 1. 上下文与单位（mm）
    app_ctx = add("APPLICATION_CONTEXT('automotive_design')")
    add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{app_ctx})")
    p_def_ctx = add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{app_ctx},'design')")
    p_ctx = add(f"PRODUCT_CONTEXT('',#{app_ctx},'mechanical')")
    prod = add(f"PRODUCT('{part_name}','{part_name}','',(#{p_ctx}))")
    pdf = add(f"PRODUCT_DEFINITION_FORMATION('','',#{prod})")
    pd = add(f"PRODUCT_DEFINITION('design','',#{pdf},#{p_def_ctx})")
    pds = add(f"PRODUCT_DEFINITION_SHAPE('','',#{pd})")

    u_len = add("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
    u_ang = add("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
    u_sol = add("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
    unc = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-06),#{u_len},'distance_accuracy_value','confusion accuracy')")
    geom_ctx = add(
        f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{unc}))"
        f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{u_len},#{u_ang},#{u_sol}))REPRESENTATION_CONTEXT('Context3D','3D Context'))"
    )

    origin_pt = add("CARTESIAN_POINT('',(0.,0.,0.))")
    z_axis = add("DIRECTION('',(0.,0.,1.))")
    x_axis = add("DIRECTION('',(1.,0.,0.))")
    world_place = add(f"AXIS2_PLACEMENT_3D('',#{origin_pt},#{z_axis},#{x_axis})")

    # 2. 顶点实体
    cp_ids: list[int] = []
    vp_ids: list[int] = []
    for v in poly.vertices:
        cp = add(f"CARTESIAN_POINT('',({v[0]:.10f},{v[1]:.10f},{v[2]:.10f}))")
        vp = add(f"VERTEX_POINT('',#{cp})")
        cp_ids.append(cp)
        vp_ids.append(vp)

    # 3. 共享有向边缓存 (a, b) -> (edge_curve_id, forward_is_a_to_b)
    edge_cache: dict[tuple[int, int], int] = {}

    def get_oriented_edge(ia: int, ib: int) -> int:
        key = (min(ia, ib), max(ia, ib))
        if key not in edge_cache:
            u, v = key
            dv = _unit(poly.vertices[v] - poly.vertices[u])
            d_id = add(f"DIRECTION('',({dv[0]:.10f},{dv[1]:.10f},{dv[2]:.10f}))")
            vec_id = add(f"VECTOR('',#{d_id},1.)")
            line_id = add(f"LINE('',#{cp_ids[u]},#{vec_id})")
            ec_id = add(f"EDGE_CURVE('',#{vp_ids[u]},#{vp_ids[v]},#{line_id},.T.)")
            edge_cache[key] = ec_id
        sense = ".T." if ia < ib else ".F."
        return add(f"ORIENTED_EDGE('',*,*,#{edge_cache[key]},{sense})")

    # 4. 面与封闭壳
    adv_faces: list[int] = []
    for f, fn in zip(poly.faces, poly.face_normals):
        oedges = [get_oriented_edge(f[i], f[(i + 1) % len(f)]) for i in range(len(f))]
        eloop = add(f"EDGE_LOOP('',({','.join(f'#{x}' for x in oedges)}))")
        fbound = add(f"FACE_OUTER_BOUND('',#{eloop},.T.)")

        n_u = _unit(fn)
        ref = _unit(poly.vertices[f[1]] - poly.vertices[f[0]])
        ref = _unit(ref - float(np.dot(ref, n_u)) * n_u)
        fn_dir = add(f"DIRECTION('',({n_u[0]:.10f},{n_u[1]:.10f},{n_u[2]:.10f}))")
        rx_dir = add(f"DIRECTION('',({ref[0]:.10f},{ref[1]:.10f},{ref[2]:.10f}))")
        p_ax = add(f"AXIS2_PLACEMENT_3D('',#{cp_ids[f[0]]},#{fn_dir},#{rx_dir})")
        plane_id = add(f"PLANE('',#{p_ax})")
        af_id = add(f"ADVANCED_FACE('',(#{fbound}),#{plane_id},.T.)")
        adv_faces.append(af_id)

    shell_id = add(f"CLOSED_SHELL('',({','.join(f'#{x}' for x in adv_faces)}))")
    solid_id = add(f"MANIFOLD_SOLID_BREP('{part_name}',#{shell_id})")
    rep_id = add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('{part_name}',(#{solid_id},#{world_place}),#{geom_ctx})")
    add(f"SHAPE_DEFINITION_REPRESENTATION(#{pds},#{rep_id})")

    ts_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    header = (
        "ISO-10303-21;\n"
        "HEADER;\n"
        "FILE_DESCRIPTION(('STEP AP214 Oblique Tool B-Rep'),'2;1');\n"
        f"FILE_NAME('{out.name}','{ts_iso}',('Engineer'),('MechanicalCAD'),'','GB Spatial Cutting 3.0','');\n"
        "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\n"
        "ENDSEC;\n"
        "DATA;\n"
    )
    footer = "ENDSEC;\nEND-ISO-10303-21;\n"
    out.write_text(header + "\n".join(lines) + "\n" + footer, encoding="utf-8")
    return out
