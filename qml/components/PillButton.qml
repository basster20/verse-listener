import QtQuick

/*
 * Compact rounded action pill used by VSL detection-row controls:
 *
 *   "Add to queue"  pl-[8px] pr-[10px] pt-[6px] pb-[5px]
 *   "Present"       pl-[6px] pr-[8px]  pt-[6px] pb-[5px]
 *   both: rounded-full, bg dark-200 (surface1), 0.5 px dark-250 border,
 *         text-[12px] font-medium tracking-[-0.36px] leading-none light-50,
 *         4 px gap to a 12 px icon, hover bg dark-250 (surface2),
 *         150 ms colour transition.
 *
 * The pill family is distinct from the 36 px V2Button; it is used for compact
 * inline row actions where a full button would dominate the content.
 */
Item {
    id: root

    property string label: ""
    property string icon: ""
    property bool enabled: true
    property real iconSize: 12
    property real leftPadding: 8
    property real rightPadding: 10

    signal clicked()

    implicitHeight: Math.round(24 * Design.uiScale)
    implicitWidth: pillRow.implicitWidth + root.leftPadding + root.rightPadding
    opacity: enabled ? 1 : 0.5
    activeFocusOnTab: true

    readonly property bool hovered: area.containsMouse && enabled
    readonly property bool pressed: area.pressed && enabled

    Keys.onReturnPressed: if (enabled) root.clicked()
    Keys.onEnterPressed: if (enabled) root.clicked()
    Keys.onSpacePressed: if (enabled) root.clicked()

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        border.width: 1
        border.color: root.activeFocus ? Design.focusRing : Design.borderSubtle
        color: root.pressed ? Design.surface3
             : root.hovered ? Design.surface2
             : Design.surface1
        scale: root.pressed ? Design.pressScale : 1

        Behavior on color { ColorAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
    }

    Row {
        id: pillRow
        anchors.centerIn: parent
        scale: root.pressed ? Design.pressScale : 1
        Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
        spacing: 4

        Icon {
            visible: root.icon !== ""
            name: root.icon
            size: root.iconSize
            color: root.enabled ? Design.textPrimary : Design.textDisabled
            anchors.verticalCenter: parent.verticalCenter
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: root.label
            color: root.enabled ? Design.textPrimary : Design.textDisabled
            font.family: Design.uiFamily
            font.pixelSize: Design.fontLabel
            font.weight: Font.Medium
            font.letterSpacing: -0.36 * Design.trackingScale
        }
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
}
