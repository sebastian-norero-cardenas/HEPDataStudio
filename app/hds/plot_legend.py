# SPDX-License-Identifier: GPL-3.0-only
"""Legends above the axes of search and resonance diagnostics."""


def above_axes(ax, columns, size, color, compact, spacing=1.25):
    """Use the horizontal room before taking a third row from the plot."""
    opts = {}
    if compact:
        width = ax.get_position().width * ax.figure.get_figwidth()
        columns = min(columns, 3 if width >= 3.75 else 2)
        opts = {"borderpad": 0.05, "labelspacing": 0.18}
    return ax.legend(
        loc="lower left",
        bbox_to_anchor=(0, 1.01),
        ncols=columns,
        frameon=False,
        fontsize=size - 1 if compact else size,
        labelcolor=color,
        handlelength=1.6,
        columnspacing=spacing,
        borderaxespad=0,
        **opts,
    )
