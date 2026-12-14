from flask import current_app, jsonify
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.business_reset import create_media_cleanup_jobs_for_values, process_media_cleanup_jobs_after_delete
from app.extensions import db


def delete_admin_record(record, resource, record_id, media_values=()):
    try:
        media_job_ids = create_media_cleanup_jobs_for_values(media_values)
        db.session.delete(record)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        current_app.logger.exception('Admin %s deletion blocked by database references id=%s', resource, record_id)
        return jsonify({'error': f'Unable to delete {resource} because related records still reference it.'}), 409
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('Admin %s deletion failed id=%s; transaction rolled back', resource, record_id)
        return jsonify({'error': f'{resource.capitalize()} deletion failed; the database transaction was rolled back.'}), 500

    response = {'deleted': True, 'id': record_id}
    if media_job_ids:
        cleanup = process_media_cleanup_jobs_after_delete(media_job_ids)
        response['media_cleanup'] = {
            'queued': len(media_job_ids),
            'completed': cleanup['completed'],
            'pending': cleanup['pending'],
        }
    return jsonify(response), 200
