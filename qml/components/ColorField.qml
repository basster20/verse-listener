import QtQuick
import QtQuick.Dialogs

/*
 * Swatch + normalised hex readout; opens the platform colour dialog.
 *
 * VSL colour row: rounded-[8px], 1 px dark-250 boundary,
 * dark-200 fill, a square sample and a 12 px hex value. The control only emits
 * `picked`; the owner (the Alerts composer) decides which alert property the
 * colour belongs to, so background and text colour stay independent.
 */
Item {
    id: root

    property color value: "#ffffff"
    property string title: "Choose colour"

    signal picked(color color)

    implicitHeight: 40
    implicitWidth: 160
    activeFocusOnTab: true

    readonly property bool hovered: area.containsMouse
    readonly property string normalised: String(value).toUpperCase()

    Keys.onSpacePressed: dialog.open()
    Keys.onReturnPressed: dialog.open()
    Keys.onEnterPressed: dialog.open()

    Rectangle {
        anchors.fill: parent
        radius: 8
        color: Design.surface1
        border.width: 1
        border.color: root.activeFocus ? Design.focusRing
                      : (root.hovered ? Design.buttonBorder : Design.borderSubtle)
        Behavior on border.color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }

    Rectangle {
        id: swatch
        width: 24
        height: 24
        radius: 5
        anchors.left: parent.left
        anchors.leftMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        color: root.value
        border.width: 1
        border.color: "#55000000"
    }

    Text {
        anchors.left: swatch.right
        anchors.leftMargin: 10
        anchors.right: format.left
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        text: root.normalised
        color: Design.textPrimary
        elide: Text.ElideRight
        font.family: Design.uiFamily
        font.pixelSize: 12
        font.weight: Font.Medium
        font.letterSpacing: -0.12
    }

    Text {
        id: format
        anchors.right: chevron.left
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        text: "HEX"
        visible: root.width >= 130
        color: Design.textTertiary
        font.family: Design.uiFamily
        font.pixelSize: 9
        font.letterSpacing: 0.5
    }

    Icon {
        id: chevron
        anchors.right: parent.right
        anchors.rightMargin: 9
        anchors.verticalCenter: parent.verticalCenter
        name: "chevron-down"
        size: 12
        color: Design.textTertiary
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: {
            root.forceActiveFocus()
            dialog.open()
        }
    }

    ColorDialog {
        id: dialog
        title: root.title
        selectedColor: root.value
        onAccepted: root.picked(selectedColor)
    }
}
