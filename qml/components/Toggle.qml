import QtQuick

/* 46x26 pill toggle, the reference 75x40 switch scaled to inspector rows. */
Item {
    id: root

    property bool checked: false

    signal toggled(bool checked)

    implicitWidth: 46
    implicitHeight: 26

    Rectangle {
        anchors.fill: parent
        radius: 13
        color: root.checked ? Design.accent : Design.surface3
        Behavior on color { ColorAnimation { duration: Design.motionFast } }
    }

    Rectangle {
        width: 20
        height: 20
        radius: 10
        y: 3
        x: root.checked ? parent.width - width - 3 : 3
        color: "#ffffff"
        Behavior on x { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: root.toggled(!root.checked)
    }
}
