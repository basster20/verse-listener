import QtQuick
import "../../components"

Section {
    id: root

    property var theme: null

    title: "Effects"
    expanded: false

    Row {
        width: parent.width
        spacing: 12

        FieldLabel {
            text: "Text shadow"
            anchors.verticalCenter: parent.verticalCenter
        }

        Item { width: parent.width - 180; height: 1 }

        Toggle {
            checked: root.theme ? root.theme.shadowEnabled : false
            onToggled: root.theme.shadowEnabled = checked
        }
    }

    ValueSlider {
        label: "Offset X"
        from: -20
        to: 20
        stepSize: 0.5
        decimals: 1
        value: root.theme ? root.theme.shadowOffsetX : 0
        suffix: " px"
        onMoved: if (root.theme) root.theme.shadowOffsetX = value
    }

    ValueSlider {
        label: "Offset Y"
        from: -20
        to: 20
        stepSize: 0.5
        decimals: 1
        value: root.theme ? root.theme.shadowOffsetY : 3
        suffix: " px"
        onMoved: if (root.theme) root.theme.shadowOffsetY = value
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Shadow colour" }

        ColorField {
            width: parent.width
            title: "Shadow colour"
            value: root.theme ? root.theme.shadowColor : "#000000"
            onPicked: root.theme.shadowColor = color
        }
    }

    ValueSlider {
        label: "Shadow opacity"
        from: 0
        to: 100
        value: root.theme ? root.theme.shadowOpacity * 100 : 55
        suffix: "%"
        onMoved: if (root.theme) root.theme.shadowOpacity = value / 100
    }

    Text {
        width: parent.width
        wrapMode: Text.WordWrap
        text: "Hard offset shadow. Blur and outline are not implemented in N-1."
        color: Design.textTertiary
        font.family: Design.uiFamily
        font.pixelSize: Design.fontCaption
    }
}
