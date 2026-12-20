"""Actual lightweight read DTO from private SQLite and synthetic providers."""
import json
from test_graphic_ai_workflow import GraphicWorkflowTests


def main():
    case = GraphicWorkflowTests('test_detection_marks_tag_and_todo_without_paid_image_call_and_cache_reuses')
    try:
        case._callSetUp()
        case.enable()
        run = case.start()
        case.step()
        case.step()
        detail = case.read(run)
        item = case.workflow.read_item(1, case.project, run['id'], case.gid)
        print(json.dumps({'detail': detail, 'item': item}, ensure_ascii=True))
    finally:
        case.doCleanups()


if __name__ == '__main__':
    main()
