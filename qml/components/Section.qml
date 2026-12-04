import QtQuick

/* Accordion section: title row, chevron, 1px separator, content column. */
Column {
    id: root

    objectName: "inspectorSection"

    property string title: ""
    property bool expanded: true
    default property alias content: body.data

    width: parent ? parent.width : 0
    spacing: 0

    Item {
        objectName: "sectionHeader"
        width: parent.width
        height: 56

        Text {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            text: root.title
            color: Design.textPrimary
            font.family: Design.uiFamily
            font.pixelSize: 15
            font.weight: Font.Medium
        }

        Icon {
            anchors.right: parent.right
            anchors.rightMargin: 2
            anchors.verticalCenter: parent.verticalCenter
            name: "chevron-down"
            size: 16
            color: Design.textSecondary
            rotation: root.expanded ? 0 : -90
            Behavior on rotation { NumberAnimation { duration: 120 } }
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: root.expanded = !root.expanded
        }
    }

    Rectangle {
        width: parent.width
        height: 1
        color: Design.surface2
    }

    Column {
        id: body
        objectName: "sectionBody"
        width: parent.width
        visible: root.expanded
        spacing: 16
        topPadding: 24
        bottomPadding: 24
    }
}
