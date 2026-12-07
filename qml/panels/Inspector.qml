import QtQuick
import QtQuick.Controls
import "../components"
import "inspector"

/* Right column: theme name, then the accordion styling sections. */
Rectangle {
    id: root

    color: Design.bgPanel

    readonly property var theme: App.themes.activeTheme

    PatternBackdrop {
        inset: 0
    }

    Rectangle {
        anchors.left: parent.left
        width: 1
        height: parent.height
        color: Design.surface2
    }

    ScrollView {
        id: scroll
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        ScrollBar.vertical: VslScrollBar {
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.right: parent.right
        }

        Column {
            width: Math.max(0, scroll.availableWidth - 48)
            x: 24
            topPadding: 24
            bottomPadding: 32
            spacing: 0

            Item {
                width: parent.width
                height: Math.round(48 * Design.uiScale)

                Text {
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Theme"
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontDisplay
                    font.weight: Font.DemiBold
                    font.letterSpacing: -0.4 * Design.trackingScale
                }

                Icon {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    name: "palette"
                    size: 18
                    color: Design.textSecondary
                }
            }

            Column {
                width: parent.width
                spacing: 8

                FieldLabel { text: "NAME" }

                Field {
                    width: parent.width
                    text: root.theme.themeName
                    onEditingFinished: if (text !== root.theme.themeName) root.theme.themeName = text
                }

                Text {
                    width: parent.width
                    text: root.theme.builtIn
                          ? "Built-in theme · saving creates an editable copy"
                          : "User theme · schema v1"
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                    wrapMode: Text.WordWrap
                }
            }

            Item { width: 1; height: 14 }

            LayoutSection { theme: root.theme }
            ScriptureSection { theme: root.theme }
            ReferenceSection { theme: root.theme }
            BackgroundSection { theme: root.theme }
            EffectsSection { theme: root.theme }

            Item { width: 1; height: 18 }

            Text {
                width: parent.width
                text: "Typography is stored in 1920×1080 reference pixels and scaled to every window, so themes are resolution independent."
                color: Design.textTertiary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontCaption
                lineHeight: 1.35
                wrapMode: Text.WordWrap
            }
        }
    }
}
