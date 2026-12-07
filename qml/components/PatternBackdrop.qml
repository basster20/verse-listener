import QtQuick

/*
 * The active colour theme's pattern as a faint texture under a surface's
 * content: the navigation bar, every workspace panel and the Theme Designer
 * columns. All of them draw it in window coordinates, so the pattern and its
 * gradient run on unbroken from one surface to the next, like one textured
 * sheet seen through the panels.
 *
 * Place it as the first child of the surface (so content draws over it). It
 * insets itself by the surface's 1 px border and follows its corner radius.
 * Settings -> Appearance -> Theme pattern turns it off everywhere.
 */
ThemeArt {
    id: root

    /// Multiplier on the theme's backdrop opacity, for surfaces that want less.
    property real intensity: 1
    /// The surface's border width and corner radius, kept clear of marks.
    property real inset: 1
    property real surfaceRadius: 0

    objectName: "patternBackdrop"
    anchors.fill: parent
    anchors.margins: inset
    visible: Design.themePatternEnabled
    enabled: false

    stops: Design.themeGradient
    pattern: Design.themePattern
    patternScale: Design.themePatternScale
    strength: Design.themeBackdropStrength * intensity
    fill: false
    windowSpace: true
    angle: 24
    radius: Math.max(0, surfaceRadius - inset)
}
