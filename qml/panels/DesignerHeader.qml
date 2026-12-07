import QtQuick
import "../components"

/* Designer header: title, live theme name and save state, save/close actions. */
Rectangle {
    id: root

    height: 86
    color: Design.bgApp

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Design.surface2
    }

    Column {
        anchors.left: parent.left
        anchors.leftMargin: 28
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4

        Text {
            text: App.ui.feature === "themes" ? "Theme Designer" : "Scriptures"
            color: Design.textPrimary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontDisplay
            font.weight: Font.DemiBold
            font.letterSpacing: -0.4 * Design.trackingScale
        }

        // Save state only; the theme's name lives in the library card and the
        // inspector's Name field, not as a second label here (N-1.16).
        Row {
            spacing: 8

            Rectangle {
                width: 5
                height: 5
                radius: 3
                color: Design.accent
                visible: App.themes.activeTheme.dirty
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: App.themes.activeTheme.dirty ? "Unsaved changes" : "Saved"
                color: Design.textTertiary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontSmall
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    Row {
        anchors.right: parent.right
        anchors.rightMargin: 24
        anchors.verticalCenter: parent.verticalCenter
        spacing: 10

        AppButton {
            label: "Save changes"
            variant: "primary"
            implicitWidth: Math.round(152 * Design.uiScale)
            implicitHeight: 50
            enabled: App.themes.activeTheme.dirty
            onClicked: App.saveTheme()
        }

        AppButton {
            label: "Close"
            icon: "close"
            variant: "soft"
            implicitWidth: Math.round(112 * Design.uiScale)
            implicitHeight: 50
            onClicked: App.ui.setFeature("scriptures")
        }
    }
}
