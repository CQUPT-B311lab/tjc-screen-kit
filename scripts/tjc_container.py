# -*- coding: utf-8 -*-
"""容器与图片成员工具。

实现在 `build_sorter.py`，自产工程回归见 `verify_truth.py`。
本模块只做一层薄封装，让示例和二次开发不必直接依赖脚本内部的路径常量；
将来把实现搬进独立模块时，改这一处即可。
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from build_sorter import (  # noqa: E402
    TAG_IB,
    TAG_I,
    TAG_IS,
    TAG_PA,
    TAG_TEXT,
    TAG_ZI,
    build_container,
    build_i_member,
    build_main_hmi,
    build_png_member,
    selfcheck_container,
)

__all__ = [
    "TAG_TEXT", "TAG_PA", "TAG_I", "TAG_IS", "TAG_IB", "TAG_ZI",
    "build_container", "selfcheck_container", "build_main_hmi",
    "build_i_member", "build_png_member",
]
