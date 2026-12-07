import QtQuick
import QtQuick.Controls
import "../components"

/* VSL reference browser: translation, search field, chapter and verse rows. */
PanelFrame {
    id: root

    showHeader: false

    Column {
        anchors.fill: parent
        anchors.margins: Math.max(8, Design.panelPadding - 4)
        spacing: 10

        Row {
            width: parent.width
            height: Math.round(36 * Design.uiScale)
            spacing: 8

            // The VSL Scripture toolbar dropdown. This used to be a
            // painted button with only a hover area: clicking it did nothing.
            // The shared Select owns the popup, keyboard focus and the
            // above/below placement, and its signal is the one the rest of the
            // app already uses to switch the authoritative corpus.
            Select {
                id: translationButton
                objectName: "bookTranslationSelect"
                visible: parent.width > 560
                width: Math.round(130 * Design.uiScale)
                height: Math.round(36 * Design.uiScale)
                fieldHeight: Math.round(36 * Design.uiScale)
                abbreviateValue: true
                abbreviateOptions: true
                options: App.workspace.bibleTranslationOptions
                value: App.workspace.bibleTranslation.toLowerCase()
                onSelected: function (value) {
                    if (!App.setBibleTranslation(value))
                        App.notify("That translation is not installed")
                }
            }

            Rectangle {
                id: bibleButton
                objectName: "bibleBookButton"
                width: 36; height: 36; radius: 8
                color: bibleArea.containsMouse ? Design.surface2 : Design.surface1
                property string tooltip: "Browse Bible"
                Icon { anchors.centerIn: parent; name: "book"; size: 16; color: Design.textSecondary }
                MouseArea {
                    id: bibleArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: App.openBibleBrowser()
                }
                ToolTip.visible: bibleArea.containsMouse
                ToolTip.text: "Browse Bible"
                ToolTip.delay: 400
            }

            Rectangle {
                width: 36; height: 36; radius: 8
                color: Design.surface1
                Icon { anchors.centerIn: parent; name: "history"; size: 16; color: Design.textSecondary }
            }

            Rectangle {
                id: displayModeButton
                objectName: "verseDisplayModeButton"
                width: Math.round(76 * Design.uiScale)
                height: Math.round(36 * Design.uiScale)
                radius: 8
                border.width: 1
                border.color: App.ui.displayMode === "auto" ? Design.accent : "transparent"
                color: App.ui.displayMode === "auto"
                     ? (modeArea.containsMouse ? Qt.darker(Design.accentSoft, 1.15) : Design.accentSoft)
                     : (modeArea.containsMouse ? Design.surface2 : Design.surface1)

                Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

                property string tooltip: "Verse display mode: "
                                        + (App.ui.displayMode === "auto" ? "Auto" : "Manual")

                Row {
                    anchors.centerIn: parent
                    spacing: 5
                    Icon {
                        name: App.ui.displayMode === "auto" ? "sparkles" : "eye"
                        size: 14
                        color: App.ui.displayMode === "auto" ? Design.accent : Design.textSecondary
                    }
                    Text {
                        text: App.ui.displayMode === "auto" ? "Auto" : "Manual"
                        color: Design.textPrimary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontSmall
                        font.weight: Font.Medium
                    }
                }

                MouseArea {
                    id: modeArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        App.ui.toggleDisplayMode()
                        App.notify(App.ui.displayMode === "auto"
                                   ? "Verse display mode: Auto"
                                   : "Verse display mode: Manual — detections wait for Present")
                    }
                }
                ToolTip.visible: modeArea.containsMouse
                ToolTip.text: displayModeButton.tooltip
                ToolTip.delay: 400
            }

            Field {
                id: reference
                objectName: "referenceSearch"
                width: Math.max(80, parent.width - x - 36 - 36 - 2 * parent.spacing)
                height: Math.round(36 * Design.uiScale)
                placeholderText: "Search reference"
                text: App.workspace.referenceQuery
                onTextChanged: App.workspace.setReferenceQuery(text)
                // Enter submits the query to the retrieval engine; the ranked
                // results replace this list and nothing goes live yet.
                submitOnEnter: true
                onSubmitted: function(text) { App.searchScriptures(text) }
            }

            Rectangle {
                width: 36; height: 36; radius: 8
                color: previousArea.containsMouse ? Design.surface2 : Design.surface1
                property string tooltip: "Previous passage"
                Icon { anchors.centerIn: parent; name: "chevron-left"; size: 16; color: Design.textSecondary }
                MouseArea {
                    id: previousArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: App.previousVerse()
                }
                ToolTip.visible: previousArea.containsMouse
                ToolTip.text: "Previous passage"
                ToolTip.delay: 400
            }

            Rectangle {
                width: 36; height: 36; radius: 8
                color: nextArea.pressed ? Design.accentPress
                     : nextArea.containsMouse ? Qt.lighter(Design.accent, 1.08)
                     : Design.accent

                Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

                property string tooltip: "Next passage"
                Icon { anchors.centerIn: parent; name: "chevron-right"; size: 16; color: "#ffffff" }
                MouseArea {
                    id: nextArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: App.nextVerse()
                }
                ToolTip.visible: nextArea.containsMouse
                ToolTip.text: "Next passage"
                ToolTip.delay: 400
            }
        }

        Row {
            id: chapterRow
            width: parent.width
            height: Math.round(28 * Design.uiScale)
            spacing: 8

            Text {
                id: chapter
                objectName: "chapterCaption"
                anchors.verticalCenter: parent.verticalCenter
                width: Math.max(80, parent.width - followStatus.width
                                - followButton.width - stopFollowButton.width - 32)
                // Derived from the presented passage: "Psalm 23:1-4" -> "PSALM 23".
                text: App.presentation.reference.replace(/:.*$/, "").toUpperCase()
                color: Design.textSecondary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontSmall
                font.weight: Font.Medium
                font.letterSpacing: 0.6
                elide: Text.ElideRight
            }

            Text {
                id: followStatus
                objectName: "readingFollowStatus"
                anchors.verticalCenter: parent.verticalCenter
                text: App.navigation.followState === "stopped"
                      ? App.workspace.bibleLanguage
                      : App.navigation.followManualOverride ? "Manual override"
                      : App.navigation.followRangeComplete ? "Range complete"
                      : App.navigation.followRange.length > 0
                        ? "Range " + App.navigation.followRange
                        : App.navigation.followState === "paused"
                          ? App.navigation.followLabel
                          : App.navigation.followDetail
                color: App.navigation.followManualOverride ? "#e0a37d"
                     : App.navigation.followState === "paused" ? "#e0a37d"
                     : (App.navigation.followState === "active" ? Design.success
                                                                : Design.textTertiary)
                font.family: Design.uiFamily
                font.pixelSize: Design.fontCaption
                elide: Text.ElideRight
            }

            AppButton {
                id: followButton
                objectName: "readingFollowToggle"
                compact: true
                width: Math.round(74 * Design.uiScale)
                height: Math.round(26 * Design.uiScale)
                anchors.verticalCenter: parent.verticalCenter
                label: App.navigation.followState === "active" ? "Pause"
                     : App.navigation.followState === "paused" ? "Resume" : "Follow"
                variant: "soft"
                onClicked: {
                    if (App.navigation.followState === "active")
                        App.pauseReadingFollow()
                    else if (App.navigation.followState === "paused")
                        App.resumeReadingFollow()
                    else
                        App.startReadingFollow()
                }
            }

            AppButton {
                id: stopFollowButton
                objectName: "readingFollowStop"
                compact: true
                width: Math.round(56 * Design.uiScale)
                height: Math.round(26 * Design.uiScale)
                anchors.verticalCenter: parent.verticalCenter
                visible: App.navigation.followState !== "stopped"
                label: "Stop"
                variant: "soft"
                onClicked: App.stopReadingFollow()
            }
        }

        ListView {
            id: verses
            objectName: "verseResults"
            width: parent.width
            height: parent.height - 44 - 10 - chapterRow.height - 10
            clip: true
            model: App.workspace.verseRows
            spacing: 4
            boundsBehavior: Flickable.StopAtBounds

            ScrollBar.vertical: VslScrollBar { }

            delegate: Item {
                id: verseRow
                required property var modelData

                // Capture the stable id before selection can reset the model.
                readonly property string rowId: String(modelData.id || "")
                readonly property bool current: modelData.kind !== "retrieval"
                                                && App.presentation.reference === modelData.reference
                readonly property bool selected: modelData.selected === true
                // Semantic and quotation matches carry a real match value
                // (cosine similarity / quoted share), shown as a percentage.
                readonly property bool showsMatch: (modelData.path === "semantic"
                                                    || modelData.path === "shingle")
                                                   && modelData.confidence !== undefined
                                                   && modelData.confidence !== null
                width: verses.width - 8
                height: Math.round(60 * Design.uiScale)

                Rectangle {
                    anchors.fill: parent
                    radius: 10
                    color: verseRow.current ? Design.accentSoft
                         : (verseRow.selected ? Design.surface2 : Design.bgPanel)
                    border.width: verseRow.current || verseRow.selected ? 1 : 0
                    border.color: Design.accent
                }

                Column {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 3

                    Item {
                        width: parent.width
                        height: referenceText.implicitHeight

                        Text {
                            id: referenceText
                            width: parent.width - matchText.width - 8
                            text: verseRow.modelData.reference
                            color: Design.textPrimary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontSmall
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }

                        // Green when this match has cleared the Auto-send
                        // threshold; grey while it is only a candidate.
                        Text {
                            id: matchText
                            objectName: "verseMatch"
                            anchors.right: parent.right
                            visible: verseRow.showsMatch
                            width: visible ? implicitWidth : 0
                            text: visible ? Math.round(verseRow.modelData.confidence * 100) + "% match" : ""
                            color: verseRow.modelData.autoEligible === true
                                   ? Design.confidence : Design.textTertiary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontCaption
                            font.weight: Font.Medium
                        }
                    }

                    Text {
                        width: parent.width
                        text: verseRow.modelData.preview
                        color: Design.textSecondary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontSmall
                        elide: Text.ElideRight
                        maximumLineCount: 2
                        wrapMode: Text.WordWrap
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        // Selecting is separate from presenting; Enter re-sends
                        // the selection without needing the mouse. The id is
                        // captured before selectRow emits rowsChanged, then the
                        // controller fetches that exact current candidate. The
                        // delegate's modelData is never used after the reset.
                        var rowId = verseRow.rowId
                        // Present the captured candidate *before* selecting.
                        // selectRow emits rowsChanged, which can destroy this
                        // delegate synchronously and abort the rest of the
                        // handler; the id lookup is stable either way.
                        App.presentManualRowById(rowId)
                        App.workspace.selectRow(verseRow.modelData)
                        verses.forceActiveFocus()
                    }
                }
            }
        }
    }
}
