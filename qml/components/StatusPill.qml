import QtQuick

Rectangle {
    property string text: ""
    property color tone: Design.textTertiary

    width: label.implicitWidth + 20
    height: 24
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
        font.pixelSize: 10
        font.weight: Font.Medium
    }
}
