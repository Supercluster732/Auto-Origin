#include <Origin.h>

int auto_origin_apply_group_style_v5(string pageName, int reverse, int scatter)
{
    GraphPage gp(pageName);
    if (!gp) return -10;
    GraphLayer gl = gp.Layers(0);
    if (!gl) return -10;
    DataPlot dp = gl.DataPlots(0);
    GroupPlot group = dp.GetGroupPlot();
    if (!group) return -11;
    Tree style;
    group.GetColormap(style);
    if (reverse) {
        vector<int> colors;
        if (scatter) colors = style.Increment.EdgeColor.nVals;
        else colors = style.Increment.LineColor.nVals;
        if (colors.GetSize() < 2) return -12;
        vector<int> flipped;
        flipped.SetSize(colors.GetSize());
        for (int i = 0; i < colors.GetSize(); i++)
            flipped[i] = colors[colors.GetSize() - 1 - i];
        if (scatter) style.Increment.EdgeColor.nVals = flipped;
        else style.Increment.LineColor.nVals = flipped;
    }
    vector<int> nester = {0};
    vector<int> stretch;
    stretch = style.Increment.Stretch.nVals;
    if (stretch.GetSize() <= (scatter ? 4 : 0)) return -14;
    stretch = 0;
    if (scatter) nester[0] = 4;
    stretch[nester[0]] = reverse ? ISM_STRETCH : ISM_ONE;
    style.Increment.Nester.nVals = nester;
    style.Increment.Stretch.nVals = stretch;
    if (group.UpdateThemeIDs(style) != 0) return -13;
    group.SetColormap(style);
    return 1;
}
