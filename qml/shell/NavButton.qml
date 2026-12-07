import QtQuick
import QtQuick.Controls
import "../components"

/* Icon-above-label tool button from the VSL right-hand nav group. */
Item {
    id: root

    objectName: "navToolButton"

    property string icon: ""
    property string label: ""
    property bool active: false
    property bool live: false
    property bool compact: false
    //: Optional theme override for this tool's surface (Alerts uses it).
    //: Empty keeps the VSL shared navigation token for every tool.
    property string backgroundOverride: ""

    signal clicked()

    // VSL `Zc` IconLabelButton: w-[56px] flex-col gap-[4px]
    // rounded-[8px] px-[8px] py-[6px] on --dark-200. The 42 px height is the
    // box those paddings produce (6 + 16 icon + 4 gap + 10 label + 6), not a
    // separate value; Compact narrows the box only to keep five tools on a
    // 780 px window. The icon is the VSL 16 px, not the 22 px screenshot
    // approximation: VSL renders at 150% scaling, where 16 CSS px measures
    // ~24 device px.
    // N-1.16: the box, icon and caption all follow Design.uiScale, so the
    // 6 + icon + 4 + caption + 6 composition holds at every window size.
    width: Math.round((root.compact ? 48 : 56) * Design.uiScale)
    height: Math.round(42 * Design.uiScale)

    readonly property bool hovered: area.containsMouse && enabled
    readonly property bool pressed: area.pressed && enabled
    readonly property bool overridden: root.backgroundOverride !== ""
    // Typed colour: Qt.lighter/darker accept a string, but the contrast
    // helpers below need colour components.
    readonly property color overrideColor: root.overridden ? root.backgroundOverride : "transparent"
    // N-1.16: tools are quiet at rest and surface on hover; the active tool
    // keeps a filled surface.  A per-theme override keeps its own colour.
    readonly property color restColor: overridden ? overrideColor : "transparent"
    readonly property color hoverColor: overridden ? Qt.lighter(overrideColor, 1.14)
                                                     : Design.surface1
    readonly property color activeColor: overridden ? Qt.lighter(overrideColor, 1.24)
                                                      : Design.surface2
    readonly property color pressedColor: overridden ? Qt.darker(overrideColor, 1.08)
                                                       : Design.surface2

    // The glyph keeps the theme's own colour unless an override would make it
    // unreadable (WCAG 1.4.11 graphical-object contrast, 3:1; 4.5:1 here for
    // the 10 px caption too). The fallback picks black or white from the
    // surface luminance, so a custom colour never produces an invisible icon.
    function _linear(channel) {
        return channel <= 0.04045 ? channel / 12.92 : Math.pow((channel + 0.055) / 1.055, 2.4)
    }

    function _luminance(colour) {
        return 0.2126 * _linear(colour.r) + 0.7152 * _linear(colour.g)
                + 0.0722 * _linear(colour.b)
    }

    function _contrast(a, b) {
        const first = _luminance(a)
        const second = _luminance(b)
        return (Math.max(first, second) + 0.05) / (Math.min(first, second) + 0.05)
    }

    // Typed colour so the JavaScript contrast helpers receive a colour, not
    // the raw token string.
    readonly property color themeForeground: root.live ? Design.accent
                                             : (root.active || root.hovered) ? Design.textPrimary
                                             : Design.textSecondary

    readonly property color foregroundColor: {
        if (!root.enabled)
            return Design.textDisabled
        if (!root.overridden || _contrast(root.themeForeground, root.overrideColor) >= 4.5)
            return root.themeForeground
        return _luminance(root.overrideColor) > 0.45 ? "#111111" : "#ffffff"
    }

    activeFocusOnTab: true
    opacity: enabled ? 1 : 0.45
    Keys.onReturnPressed: if (root.enabled) root.clicked()
    Keys.onEnterPressed: if (root.enabled) root.clicked()
    Keys.onSpacePressed: if (root.enabled) root.clicked()

    Rectangle {
        objectName: "navToolSurface"
        anchors.fill: parent
        radius: 8
        // VSL states: base --dark-200, hover --dark-250, active
        // --dark-300. There is no accent fill or accent border on the tool row.
        // A per-tool override keeps the same three steps, derived from the
        // chosen colour, so only that tool changes.
        color: root.active ? root.activeColor
             : root.pressed ? root.pressedColor
             : root.hovered ? root.hoverColor
             : root.restColor
        border.width: root.activeFocus ? 1 : 0
        border.color: Design.focusRing
        scale: root.pressed ? Design.pressScale : 1

        Behavior on color { ColorAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
    }

    Column {
        anchors.centerIn: parent
        spacing: 4
        scale: root.pressed ? Design.pressScale : 1
        Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }

        Icon {
            objectName: "navToolIcon"
            anchors.horizontalCenter: parent.horizontalCenter
            name: root.icon
            size: Math.round(16 * Design.uiScale)
            // Glyph styling stays independent of the surface override apart
            // from the readability fallback above.
            color: root.foregroundColor
        }

        Text {
            objectName: "navToolLabel"
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.label
            color: root.foregroundColor
            font.family: Design.uiFamily
            font.pixelSize: Design.fontCaption
            font.weight: Font.DemiBold
            font.letterSpacing: -0.3 * Design.trackingScale
        }
    }

    Rectangle {
        width: 5
        height: 5
        radius: 3
        color: Design.live
        visible: root.live
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 7
        anchors.rightMargin: 9
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        enabled: root.enabled
        cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: {
            root.forceActiveFocus()
            root.clicked()
        }
    }

    ToolTip.visible: area.containsMouse && root.enabled
    ToolTip.text: root.label
    ToolTip.delay: 500
}
