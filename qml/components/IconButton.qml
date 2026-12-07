import QtQuick
import QtQuick.Controls

/*
 * Square icon-only button used by VSL tool controls.
 *
 * Geometry: 32 px (the 36 px variant keeps the same shape), 8 px corner
 * radius, a 0.5 px transparent border and transparent fill at rest. Hover uses
 * surface1 with a surface2 border; active uses the same filled treatment. The
 * icon is 22 px and colour transitions run for 150 ms. The treatment is flat,
 * with no gradient tile or top-edge highlight.
 */
Item {
    id: root

    property string icon: "plus"
    property string tooltip: ""
    property bool active: false
    property bool enabled: true
    property real iconSize: 22
    property real buttonSize: Math.round(32 * Design.uiScale)
    property real buttonRadius: 8
    property color baseColor: Design.buttonBg

    signal clicked()

    width: buttonSize
    height: buttonSize
    opacity: enabled ? 1 : 0.45
    activeFocusOnTab: true

    readonly property bool hovered: area.containsMouse && enabled
    readonly property bool pressed: area.pressed && enabled

    Keys.onReturnPressed: if (enabled) root.clicked()
    Keys.onEnterPressed: if (enabled) root.clicked()
    Keys.onSpacePressed: if (enabled) root.clicked()

    Rectangle {
        anchors.fill: parent
        radius: root.buttonRadius
        border.width: 1
        border.color: root.activeFocus ? Design.focusRing
                      : (root.active || root.hovered) ? Design.borderSubtle
                      : "transparent"
        color: root.active ? Design.surface2
             : root.pressed ? Design.surface2
             : root.hovered ? Design.surface1
             : "transparent"
        scale: root.pressed ? Design.pressScale : 1

        Behavior on color { ColorAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
    }

    Icon {
        anchors.centerIn: parent
        scale: root.pressed ? Design.pressScale : 1
        Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
        name: root.icon
        size: root.iconSize
        color: root.active ? Design.accent
             : root.enabled ? (root.hovered ? Design.textPrimary : Design.textSecondary)
             : Design.textDisabled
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

    ToolTip.visible: root.hovered && root.tooltip !== ""
    ToolTip.text: root.tooltip
    ToolTip.delay: 500
}
