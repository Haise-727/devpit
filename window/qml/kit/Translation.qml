pragma Singleton
import QtQuick

// One place every word on screen passes through, for the day it is translated.
QtObject {
    function tr(text) { return text; }
}
