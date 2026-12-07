import QtQuick
import "../../components"

Section {
    id: root

    property var theme: null

    title: "Layout"

    function boxCells() {
        if (!root.theme)
            return []
        var width = 1920 * root.theme.contentWidth
        var height = 1080 * root.theme.textAreaHeight
        var x = (1920 - width) / 2
        var y = root.theme.verticalAlign === 0 ? 1080 * 0.06
              : root.theme.verticalAlign === 2 ? 1080 - height - 1080 * 0.06
              : (1080 - height) / 2
        return [
            { label: "X", value: Math.round(x) },
            { label: "Y", value: Math.round(y) },
            { label: "W", value: Math.round(width) },
            { label: "H", value: Math.round(height) }
        ]
    }

    Column {
        width: parent.width
        spacing: 16

        FieldLabel { text: "Alignment" }

        Row {
            spacing: 8

            Trough {
                iconOnly: true
                segmentHeight: Math.round(36 * Design.uiScale)
                options: [
                    { value: 0, icon: "align-left" },
                    { value: 1, icon: "align-center" },
                    { value: 2, icon: "align-right" }
                ]
                value: root.theme ? root.theme.textAlignment : 1
                onSelected: root.theme.textAlignment = value
            }

            Trough {
                iconOnly: true
                segmentHeight: Math.round(36 * Design.uiScale)
                options: [
                    { value: 0, icon: "valign-top" },
                    { value: 1, icon: "valign-middle" },
                    { value: 2, icon: "valign-bottom" }
                ]
                value: root.theme ? root.theme.verticalAlign : 1
                onSelected: root.theme.verticalAlign = value
            }
        }

        ValueSlider {
            label: "Content width"
            from: 40
            to: 100
            value: root.theme ? root.theme.contentWidth * 100 : 84
            suffix: "%"
            onMoved: if (root.theme) root.theme.contentWidth = value / 100
        }

        ValueSlider {
            label: "Text area height"
            from: 30
            to: 100
            value: root.theme ? root.theme.textAreaHeight * 100 : 78
            suffix: "%"
            onMoved: if (root.theme) root.theme.textAreaHeight = value / 100
        }

        FieldLabel { text: "COMPUTED BOX · 1920×1080" }

        Grid {
            id: grid
            width: parent.width
            columns: 2
            columnSpacing: 8
            rowSpacing: 8

            Repeater {
                model: root.boxCells()

                delegate: Rectangle {
                    required property var modelData

                    width: (grid.width - 8) / 2
                    height: Math.round(40 * Design.uiScale)
                    radius: 8
                    color: Design.surface1

                    Row {
                        anchors.left: parent.left
                        anchors.leftMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 12

                        Text {
                            text: modelData.label
                            color: Design.textTertiary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontSmall
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: modelData.value + " px"
                            color: Design.textSecondary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontLabel
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                }
            }
        }
    }
}
