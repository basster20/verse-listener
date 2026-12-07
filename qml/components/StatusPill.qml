import QtQuick

Rectangle {
    property string text: ""
    property color tone: Design.textTertiary

    width: label.implicitWidth + 20
    height: Math.round(24 * Design.uiScale)
    radius: 12
    color: Design.surface1
    border.width: 1
    border.color: Design.surface2

    Text {
        id: label
        anchors.centerIn: parent
        text: parent.text
        color: parent.tone
        font.family: Design.uiFamily
        font.pixelSize: Design.fontCaption
        font.weight: Font.Medium
    }
}
