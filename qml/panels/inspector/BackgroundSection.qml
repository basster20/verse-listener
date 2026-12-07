import QtQuick
import QtQuick.Dialogs
import "../../components"

Section {
    id: root

    property var theme: null

    title: "Background"

    Trough {
        segmentHeight: Math.round(34 * Design.uiScale)
        accentActive: true
        options: [
            { value: 0, label: "Solid" },
            { value: 1, label: "Gradient" },
            { value: 2, label: "Image" }
        ]
        value: root.theme ? root.theme.backgroundType : 0
        onSelected: root.theme.backgroundType = value
    }

    Column {
        width: parent.width
        spacing: 8
        visible: root.theme && root.theme.backgroundType === 0

        FieldLabel { text: "Colour" }

        ColorField {
            width: parent.width
            title: "Background colour"
            value: root.theme ? root.theme.backgroundColor : "#000000"
            onPicked: root.theme.backgroundColor = color
        }
    }

    Column {
        width: parent.width
        spacing: 16
        visible: root.theme && root.theme.backgroundType === 1

        Row {
            width: parent.width
            spacing: 12

            Column {
                width: (parent.width - 12) / 2
                spacing: 8

                FieldLabel { text: "From" }

                ColorField {
                    width: parent.width
                    title: "Gradient start"
                    value: root.theme ? root.theme.backgroundColor : "#000000"
                    onPicked: root.theme.backgroundColor = color
                }
            }

            Column {
                width: (parent.width - 12) / 2
                spacing: 8

                FieldLabel { text: "To" }

                ColorField {
                    width: parent.width
                    title: "Gradient end"
                    value: root.theme ? root.theme.backgroundColor2 : "#000000"
                    onPicked: root.theme.backgroundColor2 = color
                }
            }
        }

        ValueSlider {
            label: "Angle"
            from: 0
            to: 360
            value: root.theme ? root.theme.backgroundAngle : 135
            suffix: "°"
            onMoved: if (root.theme) root.theme.backgroundAngle = value
        }
    }

    Column {
        width: parent.width
        spacing: 12
        visible: root.theme && root.theme.backgroundType === 2

        FieldLabel { text: "Image" }

        Row {
            width: parent.width
            spacing: 8

            Rectangle {
                width: parent.width - 172
                height: Math.round(44 * Design.uiScale)
                radius: 10
                color: Design.surface1

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 12
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.theme && root.theme.backgroundImageName !== ""
                          ? root.theme.backgroundImageName : "No image selected"
                    color: root.theme && root.theme.backgroundImageName !== ""
                           ? Design.textPrimary : Design.textTertiary
                    elide: Text.ElideMiddle
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontLabel
                }
            }

            AppButton {
                label: "Browse"
                icon: "image"
                compact: true
                implicitHeight: Math.round(44 * Design.uiScale)
                onClicked: imageDialog.open()
            }

            AppButton {
                label: "Clear"
                compact: true
                implicitHeight: Math.round(44 * Design.uiScale)
                enabled: root.theme && root.theme.backgroundImage !== ""
                onClicked: root.theme.backgroundImage = ""
            }
        }
    }

    Column {
        width: parent.width
        spacing: 16

        FieldLabel { text: "OVERLAY" }

        ColorField {
            width: parent.width
            title: "Overlay colour"
            value: root.theme ? root.theme.overlayColor : "#000000"
            onPicked: root.theme.overlayColor = color
        }

        ValueSlider {
            label: "Overlay opacity"
            from: 0
            to: 100
            value: root.theme ? root.theme.overlayOpacity * 100 : 0
            suffix: "%"
            onMoved: if (root.theme) root.theme.overlayOpacity = value / 100
        }
    }

    Rectangle {
        width: parent.width
        height: 1
        color: Design.borderSubtle
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "NAVIGATION" }

        ColorField {
            width: parent.width
            title: "Alerts button background"
            value: root.theme && root.theme.alertsNavColor !== ""
                   ? root.theme.alertsNavColor : Design.surface1
            onPicked: root.theme.alertsNavColor = color
        }

        Text {
            width: parent.width
            text: "Applies only to the Alerts tool in the top navigation. "
                  + "The default follows the shared navigation surface; the icon and label keep their own colours."
            color: Design.textTertiary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontCaption
            lineHeight: 1.35
            wrapMode: Text.WordWrap
        }

        AppButton {
            label: "Use shared surface"
            compact: true
            visible: root.theme && root.theme.alertsNavColor !== ""
            onClicked: if (root.theme) root.theme.alertsNavColor = ""
        }
    }

    FileDialog {
        id: imageDialog
        title: "Choose background image"
        nameFilters: ["Images (*.png *.jpg *.jpeg *.webp *.bmp)"]
        onAccepted: if (root.theme) root.theme.backgroundImage = selectedFile.toString()
    }
}
