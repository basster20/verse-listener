import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import "../components"

/* Left column: new/import/export, the theme count, search and the theme cards. */
Rectangle {
    id: root

    color: Design.bgPanel

    PatternBackdrop {
        inset: 0
    }

    Rectangle {
        anchors.right: parent.right
        width: 1
        height: parent.height
        color: Design.surface2
    }

    Item {
        id: content
        anchors.fill: parent
        anchors.margins: 24

        Row {
            id: buttonRow
            spacing: 8

            AppButton {
                label: "New"
                icon: "plus"
                onClicked: App.newTheme()
            }

            AppButton {
                label: "Import"
                icon: "upload"
                onClicked: importDialog.open()
            }

            AppButton {
                label: "Export"
                icon: "download"
                onClicked: exportDialog.open()
            }
        }

        Text {
            id: caption
            anchors.top: buttonRow.bottom
            anchors.topMargin: 24
            text: "ALL THEMES (" + App.themes.count + ")"
            color: Design.textTertiary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontSmall
            font.weight: Font.Medium
            font.letterSpacing: 0.7
        }

        Field {
            id: search
            anchors.top: caption.bottom
            anchors.topMargin: 12
            width: parent.width
            placeholderText: "Search themes"
            text: App.themes.search
            onTextChanged: if (App.themes.search !== text) App.themes.search = text

            Icon {
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                name: "search"
                size: 15
                color: Design.textTertiary
            }

            leftPadding: 36
        }

        ListView {
            id: list
            anchors.top: search.bottom
            anchors.topMargin: 16
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            clip: true
            spacing: 12
            boundsBehavior: Flickable.StopAtBounds
            model: App.themes

            ScrollBar.vertical: VslScrollBar { }

            delegate: ThemeCard {
                width: list.width - 12
                theme: model.themeObject
                themeName: model.themeName
                builtIn: model.builtIn
                selected: App.themes.activeId === model.themeId
                onActivated: App.selectTheme(index)
                onDuplicateRequested: {
                    App.selectTheme(index)
                    App.duplicateTheme()
                }
                onDeleteRequested: App.deleteTheme(index)
            }

            footer: Item {
                width: list.width
                height: Math.round(40 * Design.uiScale)
            }
        }
    }

    FileDialog {
        id: importDialog
        title: "Import theme"
        nameFilters: ["Theme files (*.json)"]
        onAccepted: App.themes.importFile(selectedFile.toString())
    }

    FileDialog {
        id: exportDialog
        title: "Export theme"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: ["Theme files (*.json)"]
        onAccepted: App.themes.exportActive(selectedFile.toString())
    }
}
