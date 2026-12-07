import QtQuick

/* VSL settings row: 15px label, 13px description, control slot right. */
Item {
    id: root

    property string label: ""
    property string description: ""

    default property alias control: controlArea.data

    width: parent ? parent.width : 0
    // DESIGN_SPEC §10: VSL rows are 88–100 px.
    height: Math.round(Math.max(88 * Design.uiScale, textColumn.height + 32))

    Column {
        id: textColumn

        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(0, parent.width - controlArea.width - 32)
        spacing: 4

        Text {
            width: parent.width
            text: root.label
            color: Design.textPrimary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontHeading
            font.weight: Font.Medium
            wrapMode: Text.WordWrap
        }

        Text {
            width: parent.width
            visible: root.description !== ""
            text: root.description
            color: Design.textSecondary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontBody
            lineHeight: 1.45
            wrapMode: Text.WordWrap
        }
    }

    Row {
        id: controlArea
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
    }

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Design.surface2
    }
}
