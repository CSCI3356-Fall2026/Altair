from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ConnectionRequestForm, MessageForm
from .models import Connection, Conversation, Message

User = get_user_model()


@login_required
def inbox(request):
    search_query = request.GET.get("q", "").strip()

    incoming_requests = Connection.objects.filter(
        receiver=request.user, status="PENDING"
    )
    sent_requests = Connection.objects.filter(
        requester=request.user, status="PENDING"
    )
    conversations = (
        request.user.conversations.prefetch_related("messages", "participants")
        .order_by("-updated_at")
    )

    # Student Discovery / Search Directory right from Messages inbox
    other_users = list(User.objects.exclude(id=request.user.id).select_related("profile"))
    if search_query:
        search_lower = search_query.lower()
        other_users = [
            u for u in other_users
            if search_lower in u.username.lower()
            or search_lower in u.first_name.lower()
            or search_lower in u.last_name.lower()
            or search_lower in u.email.lower()
            or (u.profile and search_lower in u.profile.major_1.lower())
        ]

    # Map connection statuses directly onto user objects
    connections = Connection.objects.filter(
        Q(requester=request.user) | Q(receiver=request.user)
    )
    connection_status_map = {}
    for conn in connections:
        other_id = conn.receiver_id if conn.requester_id == request.user.id else conn.requester_id
        connection_status_map[other_id] = conn.status

    for u in other_users:
        u.connection_status = connection_status_map.get(u.id)

    context = {
        "incoming_requests": incoming_requests,
        "sent_requests": sent_requests,
        "conversations": conversations,
        "other_users": other_users,
        "search_query": search_query,
    }
    return render(request, "messaging/inbox.html", context)


@login_required
def send_connection_request(request, receiver_id):
    receiver = get_object_or_404(User, id=receiver_id)

    if receiver == request.user:
        messages.error(request, "You cannot send a connection request to yourself.")
        return redirect("inbox")

    existing_connection = Connection.objects.filter(
        requester=request.user, receiver=receiver
    ).first() or Connection.objects.filter(
        requester=receiver, receiver=request.user
    ).first()

    if existing_connection:
        if existing_connection.status == "ACCEPTED":
            messages.info(request, f"You are already connected with {receiver.get_full_name() or receiver.username}.")
        elif existing_connection.status == "PENDING":
            messages.info(request, f"A connection request with {receiver.get_full_name() or receiver.username} is already pending.")
        else:
            messages.error(request, "Unable to send connection request.")
        return redirect("inbox")

    if request.method == "POST":
        form = ConnectionRequestForm(request.POST)
        if form.is_valid():
            conn = form.save(commit=False)
            conn.requester = request.user
            conn.receiver = receiver
            conn.status = "PENDING"
            conn.save()
            messages.success(request, f"Connection request sent to {receiver.get_full_name() or receiver.username}!")
            return redirect("inbox")
    else:
        form = ConnectionRequestForm()

    return render(request, "messaging/send_request.html", {"form": form, "receiver": receiver})


@login_required
def respond_connection_request(request, connection_id):
    connection = get_object_or_404(Connection, id=connection_id, receiver=request.user)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "accept":
            connection.status = "ACCEPTED"
            connection.save()
            
            # Automatically create or fetch conversation thread
            conversation = Conversation.get_or_create_for_users(
                connection.requester, connection.receiver
            )
            messages.success(
                request,
                f"Accepted connection with {connection.requester.get_full_name() or connection.requester.username}!"
            )
            return redirect("conversation_detail", conversation_id=conversation.id)

        elif action == "decline":
            connection.status = "DECLINED"
            connection.save()
            messages.info(request, "Connection request declined.")

    return redirect("inbox")


@login_required
def conversation_detail(request, conversation_id):
    conversation = get_object_or_404(Conversation, id=conversation_id)

    if request.user not in conversation.participants.all():
        return HttpResponseForbidden("You are not a participant in this conversation.")

    other_user = conversation.get_other_participant(request.user)
    if not Connection.are_connected(request.user, other_user):
        messages.error(request, "Direct messaging is disabled because you are no longer connected.")
        return redirect("inbox")

    # Mark incoming unread messages as read
    conversation.messages.filter(is_read=False).exclude(sender=request.user).update(is_read=True)

    if request.method == "POST":
        form = MessageForm(request.POST)
        if form.is_valid():
            msg = form.save(commit=False)
            msg.conversation = conversation
            msg.sender = request.user
            msg.save()
            conversation.save()
            return redirect("conversation_detail", conversation_id=conversation.id)
    else:
        form = MessageForm()

    context = {
        "conversation": conversation,
        "other_user": other_user,
        "chat_messages": conversation.messages.all(),
        "form": form,
    }
    return render(request, "messaging/conversation_detail.html", context)
