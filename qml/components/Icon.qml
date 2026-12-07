import QtQuick
import QtQuick.Shapes
import "IconAssets.js" as IconAssets

/*
 * VSL icon set.
 *
 * Feature, navigation and toolbar glyphs are solid fills. Utility and
 * formatting controls — add, close, minus, search, trash, copy, more,
 * maximize/fit, the chevrons, import/export, undo, text alignment and vertical
 * alignment — use VSL's stroked vectors, each with its own viewBox and stroke
 * weight (0.9–3.0 units) rather than one weight applied to every shape. Glyphs
 * outside the set (lock, bell, keyboard, sliders, …) use custom vectors on the
 * same 24 grid. There is one component and one asset map, not a second icon
 * system.
 */
Item {
    id: root

    property string name: "plus"
    property real size: 16
    property color color: Design.textPrimary
    // Optical stroke target at a 22–24 px render. Smaller icons get a tiny
    // compensating increase so captions and compact controls stay legible
    // without turning complex paths into blobs.
    property real strokeWidth: 2.0

    implicitWidth: size
    implicitHeight: size

    readonly property var solidAsset: IconAssets.get(root.name)
    readonly property var strokeAsset: IconAssets.getStroke(root.name)
    readonly property string svgPath: root.pathFor(root.name)
    readonly property bool stroked: root.strokeAsset !== null
    // VSL stroke weight converted from the glyph's viewBox into pixels,
    // with a sub-pixel floor so a 24-grid glyph at 11–12 px stays visible.
    readonly property real strokePx: root.stroked
        ? Math.max(0.75, root.strokeAsset.sw * root.size / root.strokeAsset.w)
        : 0
    readonly property real renderedStroke: Math.max(
        1.55, root.strokeWidth - Math.max(0, 22 - root.size) * 0.025)
    readonly property real pathStroke: root.renderedStroke * 24 / Math.max(1, root.size)

    function pathFor(key) {
        switch (key) {
        case "plus": return "M12 5v14M5 12h14"
        case "close": return "M18 6 6 18M6 6l12 12"
        case "minus": return "M5 12h14"
        case "check": return "M20 6 9 17l-5-5"
        case "chevron-down": return "m6 9 6 6 6-6"
        case "chevron-left": return "m15 18-6-6 6-6"
        case "chevron-right": return "m9 18 6-6-6-6"
        case "search": return "M11 4a7 7 0 1 0 0 14 7 7 0 1 0 0-14M20 20l-3.5-3.5"
        case "monitor": return "M4.5 4h15a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM8 20h8M12 16.5V20"
        case "palette": return "M12 3a9 9 0 1 0 0 18h1.5a2.5 2.5 0 0 0 0-5H13a2 2 0 0 1 0-4h4.5A3.5 3.5 0 0 0 21 8.5 5.5 5.5 0 0 0 15.5 3zM7.5 10.5h.01M10 7h.01M7.5 15h.01"
        case "settings": return "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.6-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"
        case "help": return "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18M9.5 9a2.5 2.5 0 1 1 3.6 2.3c-.7.4-1.1 1-1.1 1.7v.5M12 17h.01"
        case "black": return "M7 6h10a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1z"
        case "copy": return "M9 9h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V11a2 2 0 0 1 2-2zM5 15V5a2 2 0 0 1 2-2h8"
        case "trash": return "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"
        case "download": return "M12 3v12M7 10l5 5 5-5M5 21h14"
        case "upload": return "M12 21V9M7 14l5-5 5 5M5 3h14"
        case "play": return "M7 4.5v15l13-7.5z"
        case "book": return "M2 4h6a4 4 0 0 1 4 4v12a3 3 0 0 0-3-3H2zM22 4h-6a4 4 0 0 0-4 4v12a3 3 0 0 1 3-3h7z"
        case "type": return "M4 6h16M9 6v14M15 6v14"
        case "align-left": return "M4 6h16M4 12h10M4 18h13"
        case "align-center": return "M4 6h16M7 12h10M6 18h12"
        case "align-right": return "M4 6h16M10 12h10M7 18h13"
        case "valign-top": return "M4 4h16M12 8v12M9 11l3-3 3 3"
        case "valign-middle": return "M4 12h16M12 3v4M12 17v4M9 6l3-3 3 3M9 18l3 3 3-3"
        case "valign-bottom": return "M4 20h16M12 4v12M9 13l3 3 3-3"
        case "more": return "M5 12h.01M12 12h.01M19 12h.01"
        case "link": return "M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1.5 1.5M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1.5-1.5"
        case "grid": return "M4.5 3h4a1.5 1.5 0 0 1 1.5 1.5v4A1.5 1.5 0 0 1 8.5 10h-4A1.5 1.5 0 0 1 3 8.5v-4A1.5 1.5 0 0 1 4.5 3zM15.5 3h4A1.5 1.5 0 0 1 21 4.5v4a1.5 1.5 0 0 1-1.5 1.5h-4a1.5 1.5 0 0 1-1.5-1.5v-4A1.5 1.5 0 0 1 15.5 3zM4.5 14h4a1.5 1.5 0 0 1 1.5 1.5v4A1.5 1.5 0 0 1 8.5 21h-4A1.5 1.5 0 0 1 3 19.5v-4A1.5 1.5 0 0 1 4.5 14zM15.5 14h4a1.5 1.5 0 0 1 1.5 1.5v4a1.5 1.5 0 0 1-1.5 1.5h-4a1.5 1.5 0 0 1-1.5-1.5v-4a1.5 1.5 0 0 1 1.5-1.5z"
        case "image": return "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM8.5 8a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3M4 18l5.5-5.5 4 4L17 13l3 3"
        case "fit": return "M8 3H3v5M16 3h5v5M21 16v5h-5M8 21H3v-5"
        case "eye": return "M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6-10-6-10-6zM12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5"
        case "layers": return "m12 3 9 5-9 5-9-5zM3 13l9 5 9-5"
        case "arrow-left": return "M19 12H5M12 19l-7-7 7-7"
        case "arrow-right": return "M5 12h14M12 5l7 7-7 7"
        case "keyboard": return "M4 6h16a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2zM6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"
        case "bell": return "M6 8a6 6 0 0 1 12 0c0 5 2 6 2 6H4s2-1 2-6M10 20a2 2 0 0 0 4 0"
        case "sparkles": return "M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9zM18 15l.9 2.1 2.1.9-2.1.9L18 21l-.9-2.1-2.1-.9 2.1-.9z"
        case "mic": return "M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zM5 11a7 7 0 0 0 14 0M12 18v3M9 21h6"
        case "globe": return "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18M3 12h18M12 3c2.5 2.4 4 5.6 4 9s-1.5 6.6-4 9c-2.5-2.4-4-5.6-4-9s1.5-6.6 4-9z"
        case "card": return "M4.5 5h15a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM2.5 10h19"
        case "users": return "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2 20a7 7 0 0 1 14 0M17 11a3 3 0 1 0 0-6M16 14a6 6 0 0 1 6 6"
        case "message": return "M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H9l-5 4V5a1 1 0 0 1 1-1z"
        case "history": return "M3 12a9 9 0 1 0 3-6.7M3 4v5h5M12 8v4l3 2"
        case "list-plus": return "M4 6h10M4 12h10M4 18h7M18 12v7M14.5 15.5h7"
        case "send": return "m4 12 16-8-6 16-2.5-6z"
        case "maximize": return "M8 3H3v5M16 3h5v5M21 16v5h-5M8 21H3v-5"
        case "stop": return "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M10 9h4a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1h-4a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1z"
        case "circle-play": return "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18M10 8.5l6 3.5-6 3.5z"
        case "lock": return "M6.5 10h11a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-11a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2zM8 10V7a4 4 0 0 1 8 0v3"
        case "check-circle": return "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18M8 12l3 3 5-6"
        case "arrow-up": return "M12 19V5M5 12l7-7 7 7"
        case "pause": return "M8 5v14M16 5v14"
        case "sliders": return "M4 7h10M18 7h2M4 17h4M12 17h8M14 5v4M8 15v4"
        default: return ""
        }
    }

    // N-1.16: every glyph uses Qt's curve renderer. The default geometry
    // renderer only anti-aliases with window multisampling, which the operator
    // window does not use, so its edges were drawn 1-bit and looked jagged.
    // The curve renderer anti-aliases fills and strokes analytically on the
    // GPU at any scale, with no multisample buffers. The software backend
    // (tests, --software) ignores the hint and paints with QPainter AA.
    Shape {
        visible: root.solidAsset !== null && !root.stroked
        width: root.size
        height: root.size
        antialiasing: true
        preferredRendererType: Shape.CurveRenderer
        x:root.solidAsset !== null && root.solidAsset.x ? root.solidAsset.x * root.size / root.solidAsset.w : 0
        y: root.solidAsset !== null && root.solidAsset.y ? root.solidAsset.y * root.size / root.solidAsset.h : 0
        transform: Scale {
            origin.x: 0
            origin.y: 0
            xScale: root.solidAsset !== null ? root.size / root.solidAsset.w : 1
            yScale: root.solidAsset !== null ? root.size / root.solidAsset.h : 1
        }

        ShapePath {
            fillColor: root.color
            strokeColor: "transparent"
            strokeWidth: 0
            fillRule: root.solidAsset !== null && root.solidAsset.rule === "oddEven"
                      ? ShapePath.OddEvenFill : ShapePath.WindingFill
            PathSvg { path: root.solidAsset !== null ? root.solidAsset.d : "" }
        }
    }

    Shape {
        visible: root.stroked
        width: root.size
        height: root.size
        antialiasing: true
        preferredRendererType: Shape.CurveRenderer
        // A few VSL glyph names re-use a VSL chevron rotated a quarter
        // turn (left/right) or half a turn (download); the rotation is part of
        // the generated asset entry, not a second drawing. It is applied after
        // the viewBox scale and pivots on the icon's centre; the item
        // `rotation` property pivoted on the unscaled box, so rotated glyphs
        // drifted off-centre by a different amount at every size.
        transform: [
            Scale {
                origin.x: 0
                origin.y: 0
                xScale: root.stroked ? root.size / root.strokeAsset.w : 1
                yScale: root.stroked ? root.size / root.strokeAsset.h : 1
            },
            Rotation {
                origin.x: root.size / 2
                origin.y: root.size / 2
                angle: root.stroked && root.strokeAsset.rotate ? root.strokeAsset.rotate : 0
            }
        ]

        ShapePath {
            strokeColor: root.color
            strokeWidth: root.stroked ? root.strokePx * root.strokeAsset.w / root.size : 0
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.stroked ? root.strokeAsset.d : "" }
        }
    }

    Shape {
        visible: root.solidAsset === null && !root.stroked
        width: 24
        height: 24
        antialiasing: true
        preferredRendererType: Shape.CurveRenderer
        transform: Scale { origin.x: 0; origin.y: 0; xScale: root.size / 24; yScale: root.size / 24 }

        ShapePath {
            strokeColor: root.color
            strokeWidth: root.pathStroke
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.svgPath }
        }
    }
}
