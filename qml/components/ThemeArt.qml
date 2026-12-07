import QtQuick

/*
 * A colour theme's gradient and pattern (vsl.application.palettes.THEME_ART).
 *
 *   fill: true   the gradient with the pattern over it, rounded by `radius`
 *                (the theme cards in Settings -> Appearance)
 *   fill: false  pattern marks only, tinted by the gradient at `strength`
 *                opacity, for a faint texture over an existing surface (the
 *                navigation bar)
 *
 * The pattern is a procedural fragment shader (shaders/themepattern.frag,
 * compiled by scripts/build_shaders.py). The software renderer cannot run
 * shaders, so there the gradient is drawn on its own and the pattern is
 * omitted; a shader that fails to load falls back the same way.
 */
Item {
    id: root

    /// Five colour strings, first stop to last.
    property var stops: []
    /// One of palettes.PATTERN_KINDS, or "" for the gradient alone.
    property string pattern: ""
    /// Cell, pitch or spacing of the pattern in pixels.
    property real patternScale: 12
    /// Mark contrast when filling; mark opacity otherwise.
    property real strength: 0.4
    /// Gradient direction in degrees; 0 runs left to right.
    property real angle: 0
    property bool fill: true
    property real radius: 0
    /// Fraction of the height where a fade to transparent begins (1 = none).
    property real fadeStart: 1
    /// Lay the pattern and its gradient out in window coordinates, so separate
    /// items (panels, the navigation bar) show one unbroken pattern.
    property bool windowSpace: false

    readonly property var patternIds: ({
        "ascii": 1, "diamonds": 2, "waves": 3, "contours": 4, "triangles": 5, "hatch": 6,
        "flow": 7, "dots": 8, "grid": 9, "crosses": 10, "ripples": 11, "grain": 12
    })
    readonly property int patternId: patternIds[pattern] !== undefined ? patternIds[pattern] : 0
    // Unknown until the item is in a window; the shader waits for a real API.
    readonly property bool shaderCapable: GraphicsInfo.api !== GraphicsInfo.Unknown
                                          && GraphicsInfo.api !== GraphicsInfo.Software
    readonly property bool shaderReady: shaderLoader.item !== null
                                        && shaderLoader.item.status === ShaderEffect.Compiled

    function stopColour(index) {
        return root.stops && root.stops.length > index ? root.stops[index] : "transparent"
    }

    // Gradient without the pattern: the software renderer, or until the shader
    // is compiled. Qt's Gradient runs on one axis, so a diagonal `angle` is
    // approximated by whichever axis is closer.
    Rectangle {
        anchors.fill: parent
        visible: root.fill && !root.shaderReady
        radius: root.radius
        gradient: Gradient {
            orientation: Math.abs(Math.cos(root.angle * Math.PI / 180)) >= Math.SQRT1_2
                         ? Gradient.Horizontal : Gradient.Vertical
            GradientStop { position: 0.0; color: root.stopColour(0) }
            GradientStop { position: 0.25; color: root.stopColour(1) }
            GradientStop { position: 0.5; color: root.stopColour(2) }
            GradientStop { position: 0.75; color: root.stopColour(3) }
            GradientStop { position: 1.0; color: root.stopColour(4) }
        }
    }

    Loader {
        id: shaderLoader
        anchors.fill: parent
        active: root.shaderCapable && root.patternId > 0 && root.width > 0 && root.height > 0
                && root.stops && root.stops.length >= 5

        sourceComponent: ShaderEffect {
            // Uniform names match the block in shaders/themepattern.frag.
            property color stop0: root.stopColour(0)
            property color stop1: root.stopColour(1)
            property color stop2: root.stopColour(2)
            property color stop3: root.stopColour(3)
            property color stop4: root.stopColour(4)
            property size itemSize: Qt.size(width, height)
            property real cellSize: root.patternScale
            property real kind: root.patternId
            property real strength: root.strength
            property real angle: root.angle * Math.PI / 180
            property real fill: root.fill ? 1 : 0
            property real radius: root.radius
            property real fadeStart: root.fadeStart
            property size canvasSize: Qt.size(root.Window.width, root.Window.height)
            property real windowSpace: root.windowSpace ? 1 : 0
            // OpenGL framebuffers start at the bottom-left; the others at the top.
            property real yUp: root.GraphicsInfo.api === GraphicsInfo.OpenGL ? 1 : 0

            blending: true
            fragmentShader: Qt.resolvedUrl("shaders/themepattern.frag.qsb")
        }
    }
}
