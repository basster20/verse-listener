import QtQuick

/*
 * Segmented control (the reference "trough"): a surface.1 tray with an active
 * chip. Options are [{ value, label, icon }]; selecting never assigns to
 * `value` directly, it emits `selected` so the owner keeps its binding.
 */
Item {
    id: root

    property var options: []
    property var value
    property int segmentHeight: Math.round(38 * Design.uiScale)
    property bool accentActive: false
    property bool iconOnly: false

    signal selected(var value)

    implicitHeight: segmentHeight + 8
    implicitWidth: row.implicitWidth + 8

    Rectangle {
        anchors.fill: parent
        radius: 12
        border.width: 1
        border.color: Design.inputBorder
        gradient: Gradient {
            GradientStop { position: 0; color: Design.bgDeep }
            GradientStop { position: 1; color: Design.inputBg }
        }
    }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2

        Repeater {
            model: root.options

            delegate: Item {
                id: chip
                required property var modelData
                required property int index

                readonly property bool active: root.value === modelData.value
                readonly property bool hovered: mouse.containsMouse

                width: root.iconOnly
                       ? root.segmentHeight
                       : Math.max(root.segmentHeight, chipText.implicitWidth + 26)
                height: root.segmentHeight - 8

                Rectangle {
                    anchors.fill: parent
                    radius: 9
                    border.width: chip.active ? 1 : 0
                    border.color: root.accentActive ? Qt.lighter(Design.accent, 1.25) : Design.buttonBorder
                    gradient: chip.active ? activeChip : idleChip

                    Gradient {
                        id: activeChip
                        GradientStop {
                            position: 0
                            color: root.accentActive ? Qt.lighter(Design.accent, 1.14)
                                                     : Qt.lighter(Design.buttonBg, 1.16)
                        }
                        GradientStop {
                            position: 1
                            color: root.accentActive ? Design.accent : Design.buttonBg
                        }
                    }

                    Gradient {
                        id: idleChip
                        GradientStop { position: 0; color: chip.hovered ? Qt.lighter(Design.buttonHover, 1.1) : "transparent" }
                        GradientStop { position: 1; color: chip.hovered ? Design.buttonHover : "transparent" }
                    }
                }

                Text {
                    id: chipText
                    anchors.centerIn: parent
                    visible: !root.iconOnly && modelData.label !== undefined
                    text: modelData.label !== undefined ? modelData.label : ""
                    color: chip.active ? Design.textPrimary : Design.textSecondary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontLabel
                    font.weight: chip.active ? Font.Medium : Font.Normal
                }

                Icon {
                    anchors.centerIn: parent
                    visible: root.iconOnly || modelData.icon !== undefined
                    name: modelData.icon !== undefined ? modelData.icon : ""
                    size: 16
                    color: chip.active ? Design.textPrimary : Design.textSecondary
                }

                MouseArea {
                    id: mouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.selected(modelData.value)
                }
            }
        }
    }
}
