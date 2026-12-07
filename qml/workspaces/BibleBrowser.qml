import QtQuick
import QtQuick.Controls
import "../components"

/*
 * Manual Bible browser: the same authoritative KJV corpus retrieval uses.
 * Book -> chapter -> verse -> preview -> Present. Selecting a verse only
 * previews it; nothing reaches PresentationService until Present is clicked.
 */
Modal {
    id: root

    objectName: "bibleBrowser"
    visible: App.workspace.bibleOpen
    title: "Bible"
    cardWidth: 1180
    cardHeight: 760
    // The Modal card is capped at min(cardWidth, window - 64) and its body keeps
    // 28 px on each side, so the columns are narrower than the window between
    // 1024 and 1240 px. Decide from the width the columns actually receive: the
    // wide layout needs 300 + 260 book/chapter columns (584 with spacing) plus a
    // verse column of at least 516 for the back button, status and 220 px
    // translation control. Below 1100 the compact columns keep both clear.
    readonly property bool compactColumns: columns.width < 1100
    onClosed: App.workspace.closeBibleBrowser()

    Row {
        id: columns
        objectName: "bibleColumns"
        width: parent.width
        height: 500
        spacing: 12

        // ------------------------------------------------------------- books
        Rectangle {
            width: root.compactColumns ? 210 : 300
            height: parent.height
            radius: 10
            color: Design.surface1

            Column {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8

                Row {
                    width: parent.width
                    Text {
                        text: "Books"
                        color: Design.textPrimary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontBody
                        font.weight: Font.DemiBold
                    }
                    Item { width: parent.width - 120; height: 1 }
                    Text {
                        text: App.workspace.bibleBooks.length + " books"
                        color: Design.textTertiary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontSmall
                    }
                }

                Field {
                    id: bookFilter
                    objectName: "bibleBookFilter"
                    width: parent.width
                    height: Math.round(36 * Design.uiScale)
                    placeholderText: "Filter books"
                    onTextChanged: App.workspace.setBibleBookFilter(text)
                }

                ListView {
                    id: bookList
                    objectName: "bibleBookList"
                    width: parent.width
                    height: parent.height - 74
                    clip: true
                    model: App.workspace.bibleBooks
                    spacing: 2
                    boundsBehavior: Flickable.StopAtBounds

                    ScrollBar.vertical: VslScrollBar { }

                    section.property: "testament"
                    section.criteria: ViewSection.FullString
                    section.delegate: Rectangle {
                        width: ListView.view ? ListView.view.width : 260
                        height: Math.round(26 * Design.uiScale)
                        color: "transparent"
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: section
                            color: Design.textTertiary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontCaption
                            font.weight: Font.DemiBold
                            font.letterSpacing: 0.6
                        }
                    }

                    delegate: Item {
                        id: bookRow
                        required property var modelData
                        objectName: "bibleBook_" + modelData.name
                        width: ListView.view ? ListView.view.width : 260
                        height: Math.round(34 * Design.uiScale)
                        // The highlight reads the live selection instead of the
                        // model, so choosing a book cannot replace the model
                        // (and drop the list back to the top).
                        readonly property bool isSelected: App.workspace.bibleBook === modelData.name

                        Rectangle {
                            anchors.fill: parent
                            radius: 8
                            color: bookRow.isSelected ? Design.accentSoft
                                 : (bookArea.containsMouse ? Design.buttonHover : "transparent")
                            border.width: bookRow.isSelected ? 1 : 0
                            border.color: Design.accent
                        }

                        Text {
                            anchors.left: parent.left
                            anchors.leftMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - 68
                            text: modelData.name
                            color: bookRow.isSelected ? Design.textPrimary : Design.textSecondary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontLabel
                            elide: Text.ElideRight
                        }

                        Text {
                            anchors.right: parent.right
                            anchors.rightMargin: 20
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData.chapterCount
                            color: Design.textTertiary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontCaption
                        }

                        MouseArea {
                            id: bookArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: App.workspace.selectBibleBook(modelData.name)
                        }
                    }
                }
            }
        }

        // ---------------------------------------------------------- chapters
        Rectangle {
            width: root.compactColumns ? 170 : 260
            height: parent.height
            radius: 10
            color: Design.surface1

            Column {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8

                Text {
                    width: parent.width
                    text: App.workspace.bibleBook
                          ? App.workspace.bibleBook + " · " + App.workspace.bibleChapters.length + " chapters"
                          : "Chapters"
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontBody
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }

                GridView {
                    id: chapterGrid
                    objectName: "bibleChapterList"
                    width: parent.width
                    height: parent.height - 30
                    clip: true
                    cellWidth: 38
                    cellHeight: 38
                    model: App.workspace.bibleChapters
                    boundsBehavior: Flickable.StopAtBounds

                    ScrollBar.vertical: VslScrollBar { }

                    delegate: Item {
                        required property var modelData
                        objectName: "bibleChapter_" + modelData
                        width: Math.round(34 * Design.uiScale)
                        height: Math.round(34 * Design.uiScale)

                        Rectangle {
                            anchors.fill: parent
                            radius: 8
                            color: App.workspace.bibleChapter === modelData
                                   ? Design.accent
                                   : (chapterArea.containsMouse ? Design.surface2 : Design.bgPanel)
                        }

                        Text {
                            anchors.centerIn: parent
                            text: modelData
                            color: App.workspace.bibleChapter === modelData
                                   ? "#ffffff" : Design.textSecondary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontSmall
                        }

                        MouseArea {
                            id: chapterArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: App.workspace.selectBibleChapter(modelData)
                        }
                    }
                }
            }
        }

        // ------------------------------------------------------------ verses
        Rectangle {
            width: parent.width - (root.compactColumns ? 404 : 584)
            height: parent.height
            radius: 10
            color: Design.surface1

            Column {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8

                Row {
                    width: parent.width
                    spacing: 10

                    AppButton {
                        id: backButton
                        objectName: "bibleBackButton"
                        compact: true
                        label: App.workspace.bibleStage === "verses" ? "Chapters"
                             : App.workspace.bibleStage === "chapters" ? "Books" : "Back"
                        icon: "chevron-left"
                        enabled: App.workspace.bibleStage !== "books"
                        onClicked: App.workspace.bibleBack()
                    }

                    Text {
                        visible: !root.compactColumns
                        // The status line takes whatever the back button and the
                        // translation control leave, so no book name can push
                        // the select past the panel edge.
                        width: visible ? Math.max(0, parent.width - backButton.width
                                                  - translationSelect.width - 20) : 0
                        elide: Text.ElideRight
                        anchors.verticalCenter: parent.verticalCenter
                        text: App.workspace.bibleStatus
                        color: Design.textPrimary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontBody
                        font.weight: Font.DemiBold
                    }
                    Item {
                        visible: root.compactColumns
                        width: visible ? Math.max(0, parent.width - backButton.width
                                                  - translationSelect.width - 20) : 0
                        height: 1
                    }

                    Select {
                        id: translationSelect
                        objectName: "bibleTranslationSelect"
                        // Wide sheets show the full edition; narrow ones keep the
                        // stable abbreviation, with the full name in the dropdown
                        // and tooltip, so neither header can clip.
                        width: root.compactColumns ? 96 : 220
                        fieldHeight: Math.round(34 * Design.uiScale)
                        height: Math.round(34 * Design.uiScale)
                        abbreviateValue: root.compactColumns
                        anchors.verticalCenter: parent.verticalCenter
                        options: App.workspace.bibleTranslationOptions
                        value: App.workspace.bibleTranslation.toLowerCase()
                        onSelected: function (value) {
                            if (!App.setBibleTranslation(value))
                                App.notify("That translation is not installed")
                        }
                    }
                }

                GridView {
                    id: verseGrid
                    objectName: "bibleVerseGrid"
                    width: parent.width
                    height: 186
                    clip: true
                    model: App.workspace.bibleVerses
                    cellWidth: 46
                    cellHeight: 40
                    boundsBehavior: Flickable.StopAtBounds

                    ScrollBar.vertical: VslScrollBar { }

                    delegate: Item {
                        id: verseItem
                        required property var modelData
                        objectName: "bibleVerse_" + modelData.id
                        width: Math.round(42 * Design.uiScale)
                        height: Math.round(36 * Design.uiScale)
                        readonly property bool isSelected: App.workspace.bibleSelectedId === modelData.id

                        Rectangle {
                            anchors.fill: parent
                            radius: 8
                            color: verseItem.isSelected ? Design.accentSoft
                                 : (verseArea.containsMouse ? Design.buttonHover : Design.bgPanel)
                            border.width: verseItem.isSelected ? 1 : 0
                            border.color: Design.accent
                        }

                        Text {
                            anchors.centerIn: parent
                            text: modelData.verse
                            color: verseItem.isSelected ? Design.textPrimary : Design.textSecondary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontSmall
                        }

                        MouseArea {
                            id: verseArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: App.workspace.previewBibleVerse(modelData.id)
                        }
                    }
                }

                Rectangle {
                    width: parent.width
                    height: parent.height - 232
                    radius: 8
                    color: Design.bgPanel

                    Column {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 4

                        Text {
                            id: previewReference
                            objectName: "biblePreviewReference"
                            width: parent.width
                            text: App.workspace.biblePreview.reference || "Select a verse to preview"
                            color: Design.textPrimary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontLabel
                            font.weight: Font.DemiBold
                        }

                        Flickable {
                            width: parent.width
                            height: parent.height - 24
                            clip: true
                            contentWidth: width
                            contentHeight: previewText.implicitHeight
                            boundsBehavior: Flickable.StopAtBounds

                            ScrollBar.vertical: VslScrollBar { }

                            Text {
                                id: previewText
                                objectName: "biblePreviewText"
                                width: parent.width - 12
                                text: App.workspace.biblePreview.text || ""
                                color: Design.textSecondary
                                font.family: Design.uiFamily
                                font.pixelSize: Design.fontLabel
                                lineHeight: 1.25
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }
        }
    }

    Row {
        width: parent.width
        height: Math.round(46 * Design.uiScale)
        spacing: 10

        Text {
            objectName: "bibleFooterStatus"
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - 260
            text: App.workspace.bibleTranslationNotice !== ""
                  ? App.workspace.bibleTranslationNotice
                  : App.workspace.bibleSelectedId
                    ? "Previewing " + App.workspace.biblePreview.reference
                    : App.workspace.bibleStage === "verses"
                      ? "Chapter selected — choose a verse. No verse is presented yet."
                      : "Book → chapter → verse. Preview happens on selection."
            color: App.workspace.bibleTranslationNotice !== "" ? "#e0a37d"
                                                                : Design.textTertiary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontSmall
            elide: Text.ElideRight
        }

        Item { width: 1; height: 1 }

        AppButton {
            objectName: "bibleCloseButton"
            width: Math.round(96 * Design.uiScale)
            label: "Close"
            variant: "soft"
            onClicked: App.workspace.closeBibleBrowser()
        }

        AppButton {
            objectName: "biblePresentButton"
            width: Math.round(132 * Design.uiScale)
            label: "Present"
            variant: "primary"
            enabled: App.workspace.bibleSelectedId !== ""
            onClicked: App.presentBibleVerse()
        }
    }
}
